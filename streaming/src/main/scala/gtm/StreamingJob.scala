package gtm

import io.delta.tables.DeltaTable
import org.apache.spark.sql.{DataFrame, SparkSession}
import org.apache.spark.sql.streaming.Trigger

import java.io.{File, FileWriter}
import java.util.concurrent.TimeUnit

/**
 * Kafka (Debezium CDC) -> bronze (raw, append) -> silver (MERGE) -> gold (SQL, overwrite).
 * One streaming query; every micro-batch runs the three steps in order.
 *
 * Args (all optional): --lakehouse DIR --kafka HOST:PORT --trigger-ms N --max-offsets N
 *                      --gold-every-ms N --run-seconds N
 */
object StreamingJob {

  final case class Conf(lakehouse: String = "lakehouse", kafka: String = "localhost:59092",
                        triggerMs: Long = 1000, maxOffsets: Long = 0, goldEveryMs: Long = 0,
                        runSeconds: Long = 0)

  def parse(args: List[String], c: Conf = Conf()): Conf = args match {
    case "--lakehouse" :: v :: t     => parse(t, c.copy(lakehouse = v))
    case "--kafka" :: v :: t         => parse(t, c.copy(kafka = v))
    case "--trigger-ms" :: v :: t    => parse(t, c.copy(triggerMs = v.toLong))
    case "--max-offsets" :: v :: t   => parse(t, c.copy(maxOffsets = v.toLong))
    case "--gold-every-ms" :: v :: t => parse(t, c.copy(goldEveryMs = v.toLong))
    case "--run-seconds" :: v :: t   => parse(t, c.copy(runSeconds = v.toLong))
    case Nil                         => c
    case other                       => sys.error(s"bad args: $other")
  }

  def setupCatalog(spark: SparkSession, root: String): Unit = {
    Seq("bronze", "silver", "gold").foreach { db =>
      spark.sql(s"CREATE DATABASE IF NOT EXISTS $db LOCATION '$root/$db'")
    }
    spark.sql(
      s"""CREATE TABLE IF NOT EXISTS bronze.cdc_events (
         |  topic STRING, table_name STRING, kafka_partition INT, kafka_offset BIGINT,
         |  kafka_ts TIMESTAMP, key_json STRING, value_json STRING, op STRING, lsn BIGINT,
         |  src_ts_ms BIGINT, batch_id BIGINT, ingested_at TIMESTAMP)
         |USING delta PARTITIONED BY (table_name) LOCATION '$root/bronze/cdc_events'""".stripMargin)
    Tables.all.foreach(t => spark.sql(Tables.silverDdl(t, s"$root/silver/${t.name}")))
  }

  def main(argv: Array[String]): Unit = {
    val conf = parse(argv.toList)
    val root = new File(conf.lakehouse).getAbsolutePath
    val spark = SparkSession.builder().appName("gtm-cdc-streaming").enableHiveSupport().getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    setupCatalog(spark, root)

    new File(s"$root/_metrics").mkdirs()
    val metrics = new FileWriter(s"$root/_metrics/stream_batches.jsonl", true)
    var lastGold = 0L

    val kafka = spark.readStream.format("kafka")
      .option("kafka.bootstrap.servers", conf.kafka)
      .option("subscribePattern", "gtm\\.public\\..*")
      .option("startingOffsets", "earliest")
      .option("failOnDataLoss", "false")
    val source = if (conf.maxOffsets > 0) kafka.option("maxOffsetsPerTrigger", conf.maxOffsets) else kafka

    def processBatch(batch: DataFrame, batchId: Long): Unit = {
      val t0 = System.currentTimeMillis()
      val bronze = Cdc.toBronze(batch, batchId).persist()
      val n = bronze.count()
      if (n == 0) { bronze.unpersist(); return }
      // Idempotent append: Delta skips the write if this (appId, batchId) was already committed.
      bronze.write.format("delta").mode("append")
        .option("txnAppId", "gtm-bronze").option("txnVersion", batchId)
        .save(s"$root/bronze/cdc_events")
      val t1 = System.currentTimeMillis()

      val touched = bronze.select("table_name").distinct().collect().map(_.getString(0)).toSet
      Tables.all.filter(t => touched.contains(t.name)).foreach { t =>
        Cdc.mergeInto(DeltaTable.forName(spark, s"silver.${t.name}"),
          Cdc.latestPerKey(Cdc.changes(bronze, t), t), t)
      }
      val t2 = System.currentTimeMillis()

      val goldDue = t2 - lastGold >= conf.goldEveryMs
      if (goldDue) { Gold.refresh(spark, "silver", "gold"); lastGold = System.currentTimeMillis() }
      val t3 = System.currentTimeMillis()
      bronze.unpersist()

      metrics.write(
        s"""{"batch_id":$batchId,"rows":$n,"t_start":$t0,"t_bronze":$t1,"t_silver":$t2,""" +
          s""""t_gold":${if (goldDue) t3 else "null"},"tables":"${touched.toSeq.sorted.mkString(",")}"}""" + "\n")
      metrics.flush()
      println(s"[batch $batchId] rows=$n bronze=${t1 - t0}ms silver=${t2 - t1}ms gold=${t3 - t2}ms")
    }

    val query = source.load().writeStream
      .queryName("gtm-cdc")
      .option("checkpointLocation", s"$root/_checkpoints/gtm-cdc")
      .trigger(Trigger.ProcessingTime(conf.triggerMs, TimeUnit.MILLISECONDS))
      .foreachBatch(processBatch _)
      .start()

    if (conf.runSeconds > 0) {
      query.awaitTermination(conf.runSeconds * 1000)
      query.stop()
    } else query.awaitTermination()
    metrics.close()
    spark.stop()
  }
}
