import org.jetbrains.compose.desktop.application.dsl.TargetFormat

plugins {
    kotlin("jvm") version "2.5.0"
    kotlin("plugin.compose") version "2.5.0"
    kotlin("plugin.serialization") version "2.5.0"
    id("org.jetbrains.compose") version "1.13.0"
}

group = "com.w1zard"
version = "3.0.0"

// Compose may otherwise reuse the previous application image after a core-only update.
tasks.matching { it.name == "createDistributableImpl" }.configureEach {
    inputs.file(layout.projectDirectory.file("../compose-resources/common/wzcore.exe"))
        .withPropertyName("wzCoreExecutable")
}

kotlin {
    jvmToolchain(21)
}

dependencies {
    implementation(compose.desktop.currentOs)
    implementation("org.jetbrains.compose.material3:material3:1.13.0")
    implementation("org.jetbrains.compose.material:material-icons-extended:1.7.3")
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
                "java.management",
                "java.naming",
                "java.net.http",
                "java.prefs",
                "java.sql",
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
