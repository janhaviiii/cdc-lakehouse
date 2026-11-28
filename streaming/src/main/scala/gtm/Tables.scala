package gtm

import org.apache.spark.sql.Column
import org.apache.spark.sql.functions._
import org.apache.spark.sql.types._

/** Source table contracts. Must match schema/tables.json (a test checks this). */
object Tables {
  final case class Col(name: String, pgType: String)
  final case class TableSpec(name: String, pk: String, columns: Seq[Col]) {
    def columnNames: Seq[String] = columns.map(_.name)
  }

  private def c(n: String, t: String) = Col(n, t)

  val all: Seq[TableSpec] = Seq(
    TableSpec("accounts", "account_id", Seq(
      c("account_id", "bigint"), c("name", "text"), c("industry", "text"), c("region", "text"),
      c("segment", "text"), c("employee_count", "int"), c("annual_revenue", "decimal(14,2)"),
      c("created_at", "timestamptz"), c("updated_at", "timestamptz"))),
    TableSpec("contacts", "contact_id", Seq(
      c("contact_id", "bigint"), c("account_id", "bigint"), c("first_name", "text"),
      c("last_name", "text"), c("email", "text"), c("title", "text"), c("lifecycle_stage", "text"),
      c("created_at", "timestamptz"), c("updated_at", "timestamptz"))),
    TableSpec("opportunities", "opportunity_id", Seq(
      c("opportunity_id", "bigint"), c("account_id", "bigint"), c("name", "text"), c("owner", "text"),
      c("stage", "text"), c("amount", "decimal(12,2)"), c("close_date", "date"),
      c("created_at", "timestamptz"), c("updated_at", "timestamptz"))),
    TableSpec("support_tickets", "ticket_id", Seq(
      c("ticket_id", "bigint"), c("account_id", "bigint"), c("contact_id", "bigint"),
      c("product", "text"), c("priority", "text"), c("status", "text"), c("subject", "text"),
      c("body", "text"), c("created_at", "timestamptz"), c("sla_due_at", "timestamptz"),
      c("resolved_at", "timestamptz"), c("updated_at", "timestamptz")))
  )

  def byName(n: String): TableSpec = all.find(_.name == n).getOrElse(sys.error(s"unknown table $n"))

  private val Dec = """decimal\((\d+),(\d+)\)""".r

  /** Final Spark type in silver. */
  def sparkType(pg: String): DataType = pg match {
    case "bigint"      => LongType
    case "int"         => IntegerType
    case "text"        => StringType
    case "date"        => DateType
    case "timestamptz" => TimestampType
    case Dec(p, s)     => DecimalType(p.toInt, s.toInt)
  }

  /** How Debezium's JsonConverter encodes the type on the wire. */
  def wireType(pg: String): DataType = pg match {
    case "bigint"      => LongType
    case "int"         => IntegerType
    case "date"        => IntegerType   // days since 1970-01-01
    case _             => StringType    // text, ISO-8601 timestamptz, decimal as string
  }

  /** Convert a wire column to its silver type. */
  def decode(wire: Column, pg: String): Column = pg match {
    case "date"            => date_add(lit("1970-01-01").cast(DateType), wire)
    case "bigint" | "int"  => wire
    case "text"            => wire
    case other             => wire.cast(sparkType(other))
  }

  def rowWireSchema(t: TableSpec): StructType =
    StructType(t.columns.map(col => StructField(col.name, wireType(col.pgType))))

  def silverDdl(t: TableSpec, location: String): String = {
    val cols = t.columns.map(col => s"${col.name} ${sparkType(col.pgType).sql}") ++
      Seq("_src_lsn BIGINT", "_src_ts_ms BIGINT", "_ingested_at TIMESTAMP")
    s"""CREATE TABLE IF NOT EXISTS silver.${t.name} (${cols.mkString(", ")})
       |USING delta LOCATION '$location'
       |TBLPROPERTIES (delta.enableChangeDataFeed = true)""".stripMargin
  }
}
