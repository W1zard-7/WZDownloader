@file:Suppress("INVISIBLE_REFERENCE", "INVISIBLE_MEMBER")

import org.jetbrains.compose.desktop.application.internal.RuntimeCompressionLevel
import org.jetbrains.compose.desktop.application.tasks.AbstractJLinkTask
import java.util.zip.ZipEntry
import java.util.zip.ZipFile
import java.util.zip.ZipOutputStream
import org.jetbrains.compose.desktop.application.dsl.TargetFormat

plugins {
    kotlin("jvm") version "2.5.0"
    kotlin("plugin.compose") version "2.5.0"
    kotlin("plugin.serialization") version "2.5.0"
    id("org.jetbrains.compose") version "1.13.0"
}

group = "com.w1zard"
version = "3.0.1"

// JDK 21 constant-string sharing reduces both the installed image and its ZIP.
// This Compose 1.13 task property is internal. Recheck it when upgrading Compose/JDK.
tasks.withType<AbstractJLinkTask>().configureEach {
    compressionLevel.set(RuntimeCompressionLevel.CONSTANT_STRING_SHARING)
}

// Compose may otherwise reuse the previous application image after a core-only update.
tasks.matching { it.name == "createDistributableImpl" }.configureEach {
    inputs.file(layout.projectDirectory.file("../compose-resources/common/wzcore.exe"))
        .withPropertyName("wzCoreExecutable")
    inputs.file(layout.projectDirectory.file("../compose-resources/common/media/ffmpeg.exe"))
        .withPropertyName("wzMediaExecutable")
    inputs.dir(layout.projectDirectory.dir("../compose-resources/common/bin"))
        .withPropertyName("wzTools")
}

kotlin {
    jvmToolchain(21)
}

// Compile against the full API but ship only extended icons referenced by compiled code.
val iconCatalog by configurations.creating {
    isCanBeConsumed = false
    isTransitive = false
    attributes.attribute(Usage.USAGE_ATTRIBUTE, objects.named(Usage.JAVA_RUNTIME))
}

abstract class CollectIcons : DefaultTask() {
    @get:Classpath abstract val catalog: ConfigurableFileCollection
    @get:InputFiles @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val compiled: ConfigurableFileCollection
    @get:OutputFile abstract val output: RegularFileProperty

    @TaskAction fun collect() {
        val jar = output.get().asFile
        jar.parentFile.mkdirs()
        val references = Regex("androidx/compose/material/icons/[A-Za-z0-9_$/]+")
        ZipFile(catalog.singleFile).use { source ->
            val required = linkedSetOf<String>()
            val pending = ArrayDeque<String>()
            fun scan(bytes: ByteArray) {
                for (ref in references.findAll(bytes.toString(Charsets.ISO_8859_1))) {
                    val name = ref.value + ".class"
                    if (source.getEntry(name) != null && required.add(name)) pending.addLast(name)
                }
            }
            compiled.asFileTree.matching { include("**/*.class") }.forEach { scan(it.readBytes()) }
            while (pending.isNotEmpty()) {
                val entry = source.getEntry(pending.removeFirst())
                source.getInputStream(entry).use { scan(it.readBytes()) }
            }
            check(required.isNotEmpty()) { "No extended icon classes found" }
            ZipOutputStream(jar.outputStream().buffered()).use { out ->
                for (entry in source.entries().asSequence()) {
                    if (entry.isDirectory || (entry.name !in required && !entry.name.startsWith("META-INF/"))) continue
                    out.putNextEntry(ZipEntry(entry.name).apply { time = 0L })
                    source.getInputStream(entry).use { it.copyTo(out) }
                    out.closeEntry()
                }
            }
            logger.lifecycle("WZ packaged " + required.size + " extended icons")
        }
    }
}

val collectIcons by tasks.registering(CollectIcons::class) {
    catalog.from(iconCatalog)
    compiled.from(tasks.named("compileKotlin"))
    output.set(layout.buildDirectory.file("icons/wz-icons.jar"))
}

dependencies {
    implementation(compose.desktop.currentOs)
    implementation("org.jetbrains.compose.material3:material3:1.13.0")
    val icons = "org.jetbrains.compose.material:material-icons-extended-desktop:1.7.3"
    implementation("org.jetbrains.compose.material:material-icons-core:1.7.3")
    compileOnly(icons)
    iconCatalog(icons)
    runtimeOnly(files(collectIcons))
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.13.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-core:1.10.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-swing:1.10.1")
    implementation("net.java.dev.jna:jna:5.19.1")
    implementation("net.java.dev.jna:jna-platform:5.19.1")
}

compose.desktop {
    application {
        mainClass = "com.w1zard.wzdownloader.MainKt"
        jvmArgs += listOf("-Dfile.encoding=UTF-8")

        nativeDistributions {
            targetFormats(TargetFormat.Exe, TargetFormat.Msi)
            packageName = "WZDownloader"
            packageVersion = project.version.toString()
            description = "WZ下载器 - Google Material 3 Expressive 全能多媒体与磁力直链下载器"
            copyright = "Copyright (c) 2026 W1zard. MIT License."
            vendor = "W1zard"

            modules(
                "java.desktop",
                "java.instrument",
                "java.logging",
                "java.net.http",
                "java.prefs",
                "jdk.crypto.ec",
                "jdk.unsupported"
            )

            appResourcesRootDir.set(project.layout.projectDirectory.dir("../compose-resources"))

            windows {
                iconFile.set(project.file("../app.ico"))
                menuGroup = "WZ下载器"
                shortcut = true
                dirChooser = true
            }
        }
    }
}

tasks.register<JavaExec>("desktopRegression") {
    dependsOn("testClasses")
    classpath = sourceSets["test"].runtimeClasspath
    mainClass.set("WZRegressionKt")
    environment("APPDATA", file("build/qa-state").absolutePath)
    environment("LOCALAPPDATA", file("build/qa-state").absolutePath)
    systemProperty("java.awt.headless", "true")
    systemProperty("file.encoding", "UTF-8")
}
