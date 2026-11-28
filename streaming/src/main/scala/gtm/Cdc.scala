package gtm

import io.delta.tables.DeltaTable
import org.apache.spark.sql.expressions.Window
import org.apache.spark.sql.functions._
import org.apache.spark.sql.types._
import org.apache.spark.sql.DataFrame
import gtm.Tables.TableSpec

/** Pure CDC transforms. Each one is unit tested on its own. */
object Cdc {

  val sourceSchema: StructType = StructType(Seq(
    StructField("lsn", LongType), StructField("ts_ms", LongType), StructField("txId", LongType),
    StructField("snapshot", StringType), StructField("table", StringType)))

  def envelopeSchema(t: TableSpec): StructType = StructType(Seq(
    StructField("before", Tables.rowWireSchema(t)),
    StructField("after", Tables.rowWireSchema(t)),
    StructField("source", sourceSchema),
    StructField("op", StringType),
    StructField("ts_ms", LongType)))

  /** Kafka rows -> bronze rows. Keeps the raw JSON and adds a few columns for routing. */
  def toBronze(kafka: DataFrame, batchId: Long): DataFrame = kafka
    .where(col("value").isNotNull) // tombstones carry no data
    .select(
      col("topic"),
      element_at(split(col("topic"), "\\."), -1).as("table_name"),
      col("partition").as("kafka_partition"),
      col("offset").as("kafka_offset"),
      col("timestamp").as("kafka_ts"),
      col("key").cast("string").as("key_json"),
      col("value").cast("string").as("value_json"))
    .withColumn("op", get_json_object(col("value_json"), "$.op"))
    .withColumn("lsn", get_json_object(col("value_json"), "$.source.lsn").cast("long"))
    .withColumn("src_ts_ms", get_json_object(col("value_json"), "$.source.ts_ms").cast("long"))
    .withColumn("batch_id", lit(batchId))
    .withColumn("ingested_at", current_timestamp())

  /** Bronze rows of one table -> typed change rows. Deletes use the `before` image (has the key). */
  def changes(bronze: DataFrame, t: TableSpec): DataFrame = {
    val parsed = bronze
      .where(col("table_name") === t.name)
      .select(from_json(col("value_json"), envelopeSchema(t)).as("e"),
        col("kafka_partition"), col("kafka_offset"))
    val image = when(col("e.op") === "d", col("e.before")).otherwise(col("e.after"))
    val dataCols = t.columns.map(c => Tables.decode(image.getField(c.name), c.pgType).as(c.name))
    parsed.select(dataCols ++ Seq(
      col("e.op").as("_op"), col("e.source.lsn").as("_src_lsn"), col("e.source.ts_ms").as("_src_ts_ms"),
      col("kafka_partition"), col("kafka_offset")): _*)
  }

  /** Keep only the newest change per primary key (highest LSN, then highest Kafka offset). */
  def latestPerKey(changes: DataFrame, t: TableSpec): DataFrame = {
    val w = Window.partitionBy(col(t.pk)).orderBy(col("_src_lsn").desc, col("kafka_offset").desc)
    changes.withColumn("_rn", row_number().over(w)).where(col("_rn") === 1)
      .drop("_rn", "kafka_partition", "kafka_offset")
  }

  /**
   * Upsert + delete into silver. Rules:
   *  - newer or equal LSN wins (equal makes a replayed batch a no-op),
   *  - an older event never overwrites newer data,
   *  - a delete for a key we never saw does nothing.
   */
  def mergeInto(target: DeltaTable, latest: DataFrame, t: TableSpec): Unit = {
    val cols = t.columnNames ++ Seq("_src_lsn", "_src_ts_ms")
    val setMap = (cols.map(c => c -> s"s.$c") :+ ("_ingested_at" -> "current_timestamp()")).toMap
    target.as("t")
      .merge(latest.as("s"), s"t.${t.pk} = s.${t.pk}")
      .whenMatched("s._op = 'd' AND s._src_lsn >= t._src_lsn").delete()
      .whenMatched("s._op <> 'd' AND s._src_lsn >= t._src_lsn").updateExpr(setMap)
      .whenNotMatched("s._op <> 'd'").insertExpr(setMap)
      .execute()
  }
}
