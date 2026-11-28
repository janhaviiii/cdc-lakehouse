package gtm

import com.fasterxml.jackson.databind.ObjectMapper
import io.delta.tables.DeltaTable
import org.apache.spark.sql.{DataFrame, SparkSession}
import org.scalatest.BeforeAndAfterAll
import org.scalatest.funsuite.AnyFunSuite

import java.nio.file.{Files, Paths}
import scala.jdk.CollectionConverters._

class CdcSpec extends AnyFunSuite with BeforeAndAfterAll {

  private val tmp = Files.createTempDirectory("gtm-cdc-test").toString
  lazy val spark: SparkSession = SparkSession.builder()
    .master("local[2]").appName("cdc-test")
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
    .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    .config("spark.sql.shuffle.partitions", "2")
    .config("spark.sql.session.timeZone", "UTC")
    .config("spark.sql.warehouse.dir", s"$tmp/warehouse")
    .getOrCreate()
  import spark.implicits._

  override def afterAll(): Unit = spark.stop()

  private val opp = Tables.byName("opportunities")

  /** A Debezium JSON envelope for one opportunity change, as the JsonConverter writes it. */
  private def oppEvent(op: String, id: Long, lsn: Long, stage: String = "proposal",
                       amount: String = "1200.00"): String = {
    val row = s"""{"opportunity_id":$id,"account_id":7,"name":"Deal $id","owner":"rep_01","stage":"$stage",
                 |"amount":"$amount","close_date":20454,"created_at":"2026-01-01T10:00:00.123456Z",
                 |"updated_at":"2026-01-02T11:30:00Z"}""".stripMargin.replace("\n", "")
    val keyOnly = s"""{"opportunity_id":$id,"account_id":null,"name":null,"owner":null,"stage":null,"amount":null,"close_date":null,"created_at":null,"updated_at":null}"""
    val (before, after) = op match {
      case "d" => (keyOnly, "null")
      case _   => ("null", row)
    }
    s"""{"before":$before,"after":$after,"source":{"lsn":$lsn,"ts_ms":1767000000000,"txId":1,"snapshot":"false","table":"opportunities"},"op":"$op","ts_ms":1767000000100}"""
  }

  private def kafkaRows(events: Seq[(String, Long)]): DataFrame =
    events.map { case (json, offset) =>
      ("gtm.public.opportunities", 0, offset, new java.sql.Timestamp(0L), "k".getBytes, json.getBytes)
    }.toDF("topic", "partition", "offset", "timestamp", "key", "value")

  test("table specs match schema/tables.json") {
    val path = sys.props.getOrElse("gtm.schemaJson", "../schema/tables.json")
    val root = new ObjectMapper().readTree(Files.readAllBytes(Paths.get(path)))
    Tables.all.foreach { t =>
      val node = root.get(t.name)
      assert(node.get("pk").asText() == t.pk)
      val cols = node.get("columns").elements().asScala.map(c => (c.get(0).asText(), c.get(1).asText())).toSeq
      assert(cols == t.columns.map(c => (c.name, c.pgType)), s"mismatch in ${t.name}")
    }
  }

  test("toBronze extracts table, op and lsn, and drops tombstones") {
    val rows = kafkaRows(Seq(oppEvent("c", 1, 100) -> 0L)).union(
      Seq(("gtm.public.opportunities", 0, 1L, new java.sql.Timestamp(0L), "k".getBytes, null.asInstanceOf[Array[Byte]]))
        .toDF("topic", "partition", "offset", "timestamp", "key", "value"))
    val b = Cdc.toBronze(rows, 5L).collect()
    assert(b.length == 1)
    assert(b.head.getAs[String]("table_name") == "opportunities")
    assert(b.head.getAs[String]("op") == "c")
    assert(b.head.getAs[Long]("lsn") == 100L)
    assert(b.head.getAs[Long]("batch_id") == 5L)
  }

  test("changes decodes decimal, date and timestamp; deletes use the before image") {
    val bronze = Cdc.toBronze(kafkaRows(Seq(oppEvent("c", 1, 100) -> 0L, oppEvent("d", 2, 101) -> 1L)), 0L)
    val rows = Cdc.changes(bronze, opp).orderBy("opportunity_id").collect()
    val ins = rows(0)
    assert(ins.getAs[java.math.BigDecimal]("amount").toPlainString == "1200.00")
    assert(ins.getAs[java.sql.Date]("close_date").toString == "2026-01-01")
    assert(ins.getAs[java.sql.Timestamp]("created_at").toInstant.toString == "2026-01-01T10:00:00.123456Z")
    val del = rows(1)
    assert(del.getAs[String]("_op") == "d" && del.getAs[Long]("opportunity_id") == 2L)
  }

  test("latestPerKey keeps the highest LSN per key") {
    val bronze = Cdc.toBronze(kafkaRows(Seq(
      oppEvent("c", 1, 100, "prospecting") -> 0L,
      oppEvent("u", 1, 300, "negotiation") -> 2L,
      oppEvent("u", 1, 200, "proposal") -> 1L)), 0L)
    val out = Cdc.latestPerKey(Cdc.changes(bronze, opp), opp).collect()
    assert(out.length == 1)
    assert(out.head.getAs[String]("stage") == "negotiation")
  }

  test("mergeInto applies upserts and deletes, ignores stale events, and is idempotent") {
    spark.sql("CREATE DATABASE IF NOT EXISTS silver")
    spark.sql(Tables.silverDdl(opp, s"$tmp/silver/opportunities"))
    val target = DeltaTable.forName(spark, "silver.opportunities")
    def run(events: Seq[(String, Long)]): Unit = {
      val bronze = Cdc.toBronze(kafkaRows(events), 0L)
      Cdc.mergeInto(target, Cdc.latestPerKey(Cdc.changes(bronze, opp), opp), opp)
    }
    run(Seq(oppEvent("c", 1, 100) -> 0L, oppEvent("c", 2, 101) -> 1L, oppEvent("c", 3, 102) -> 2L))
    val batch2 = Seq(oppEvent("u", 1, 200, "closed_won", "5000.00") -> 3L, oppEvent("d", 2, 201) -> 4L,
      oppEvent("d", 99, 202) -> 5L)
    run(batch2)
    run(batch2) // replay: same result
    run(Seq(oppEvent("u", 3, 50, "closed_lost") -> 6L)) // older LSN: must be ignored
    val rows = spark.table("silver.opportunities").orderBy("opportunity_id")
      .select("opportunity_id", "stage", "amount").collect().map(r => (r.getLong(0), r.getString(1), r.getDecimal(2).toPlainString))
    assert(rows.toSeq == Seq((1L, "closed_won", "5000.00"), (3L, "proposal", "1200.00")))
  }

  test("gold SQL: account health formula on a tiny fixture") {
    spark.sql("CREATE DATABASE IF NOT EXISTS fx")
    Seq((1L, "Acme", "Software", "NA", "SMB", 50, BigDecimal("1.00"))).toDF(
      "account_id", "name", "industry", "region", "segment", "employee_count", "annual_revenue")
      .write.mode("overwrite").saveAsTable("fx.accounts")
    Seq((1L, 1L)).toDF("contact_id", "account_id").write.mode("overwrite").saveAsTable("fx.contacts")
    // open pipeline 50,000 -> 15 points; 1 won, 1 lost -> 30*2/4 = 15 points
    Seq((10L, 1L, "negotiation", BigDecimal("50000.00")), (11L, 1L, "closed_won", BigDecimal("10.00")),
      (12L, 1L, "closed_lost", BigDecimal("10.00")))
      .toDF("opportunity_id", "account_id", "stage", "amount").write.mode("overwrite").saveAsTable("fx.opportunities")
    // one open high ticket (load 2), not breached -> 40 * (1 - 2/10) = 32 points
    val ts = java.sql.Timestamp.valueOf("2026-01-01 00:00:00")
    val due = java.sql.Timestamp.valueOf("2026-01-02 00:00:00")
    Seq((100L, 1L, "open", "high", ts, due, ts)).toDF(
      "ticket_id", "account_id", "status", "priority", "created_at", "sla_due_at", "updated_at")
      .write.mode("overwrite").saveAsTable("fx.support_tickets")
    val r = Gold.compute(spark, "account_health", "fx").collect().head
    assert(r.getAs[java.math.BigDecimal]("health_score").doubleValue() == 62.0)
    assert(r.getAs[String]("health_band") == "watch")
  }
}
