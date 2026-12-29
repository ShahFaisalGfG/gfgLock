// gfgRoyal's Android design kit ("gfgRoyal Aurora"): the theme, surfaces, controls, and motion both
// Android apps share. gfgLock and Media Downloader keep byte-identical copies of this module; each app
// passes only its brand (GfgTheme(brand = Brand.Rose) or Brand.Blue).
plugins {
    alias(libs.plugins.android.library)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

android {
    namespace = "com.gfgroyal.kit"
    compileSdk = 36

    defaultConfig {
        minSdk = 26
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures { compose = true }

    testOptions { unitTests.isReturnDefaultValues = true }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    api(platform(libs.compose.bom))
    api(libs.compose.ui)
    api(libs.compose.material3)
    implementation(libs.core.ktx)
    // api: the apps' launch themes take their parent from it.
    api(libs.androidx.core.splashscreen)
    implementation(libs.haze)
    implementation(libs.androidx.graphics.shapes)
    implementation(libs.androidx.palette.ktx)

    testImplementation(libs.junit4)
}
