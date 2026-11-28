package gtm

import org.apache.spark.sql.{DataFrame, SparkSession}

import scala.io.Source

/** Gold tables are defined once, as SQL files in sql/gold. Batch (PySpark) runs the same files. */
object Gold {
  val tables: Seq[String] = Seq("pipeline_daily", "ticket_sla", "account_health")

  def sql(name: String, src: String): String = {
    val in = getClass.getResourceAsStream(s"/gold/$name.sql")
    require(in != null, s"missing resource gold/$name.sql")
    try Source.fromInputStream(in, "UTF-8").mkString.replace("${src}", src) finally in.close()
  }

  def compute(spark: SparkSession, name: String, src: String): DataFrame = spark.sql(sql(name, src))

  def refresh(spark: SparkSession, src: String, targetDb: String): Unit =
    tables.foreach { name =>
      compute(spark, name, src).write.format("delta").mode("overwrite")
        .option("overwriteSchema", "true").saveAsTable(s"$targetDb.$name")
    }
}
