// :format - gfgLock's file and vault formats in pure Kotlin (no Android dependencies), so the
// tests run on the PC against vectors made by the desktop's Python code.
import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    alias(libs.plugins.kotlin.jvm)
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
        explicitApi()
    }
}

dependencies {
    implementation(libs.bouncycastle)
    testImplementation(libs.kotlin.test)
    testImplementation(platform(libs.junit.bom))
    testImplementation(libs.junit.jupiter)
    testRuntimeOnly(libs.junit.launcher)
}

tasks.test {
    useJUnitPlatform()
    // The default Argon2id cost (256 MiB) runs on the Java heap in the reference implementation.
    maxHeapSize = "1g"
    // Files written here are opened by the desktop's Python code (tests/test_android_interop.py).
    systemProperty("gfglock.interopDir", layout.buildDirectory.dir("interop").get().asFile.absolutePath)
    outputs.dir(layout.buildDirectory.dir("interop"))
}
