// Spark Structured Streaming job: Kafka (Debezium CDC) -> Delta bronze / silver / gold.
ThisBuild / scalaVersion := "2.13.16"
ThisBuild / organization := "dev.gtm"
ThisBuild / version := "0.1.0"

val sparkVersion = "4.0.1"
val deltaVersion = "4.0.1"

// Spark 4 on Java 17/21 needs these module opens (spark-submit adds them for you).
val javaOpens = Seq(
  "java.lang", "java.lang.invoke", "java.lang.reflect", "java.io", "java.net", "java.nio",
  "java.util", "java.util.concurrent", "java.util.concurrent.atomic", "jdk.internal.ref",
  "sun.nio.ch", "sun.nio.cs", "sun.security.action", "sun.util.calendar"
).map(p => s"--add-opens=java.base/$p=ALL-UNNAMED")

lazy val root = (project in file("."))
  .settings(
    name := "gtm-streaming",
    libraryDependencies ++= Seq(
      "org.apache.spark" %% "spark-sql"            % sparkVersion % Provided,
      "org.apache.spark" %% "spark-hive"           % sparkVersion % Provided,
      "org.apache.spark" %% "spark-sql-kafka-0-10" % sparkVersion % Provided,
      "io.delta"         %% "delta-spark"          % deltaVersion % Provided,
      "org.scalatest"    %% "scalatest"            % "3.2.19"     % Test
    ),
    // Gold SQL lives in ../sql so the PySpark batch job runs the exact same files.
    Compile / unmanagedResourceDirectories += baseDirectory.value / ".." / "sql",
    Test / fork := true,
    Test / javaOptions ++= javaOpens ++ Seq("-Xmx1536m", "-Dspark.ui.enabled=false",
      s"-Dgtm.schemaJson=${(baseDirectory.value / ".." / "schema" / "tables.json").getAbsolutePath}"),
    Test / parallelExecution := false
  )
