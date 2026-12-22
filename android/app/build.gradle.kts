// :app - gfgLock for Android (Jetpack Compose, Material 3 in gfgLock's blue).
plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
}

// Release signing comes from the environment (the owner's upload key, from Doppler); without it,
// release builds stay unsigned and debug builds use the local debug key.
val releaseKeystore: String? = System.getenv("GFGLOCK_ANDROID_KEYSTORE")

android {
    namespace = "io.github.shahfaisalgfg.gfglock"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.shahfaisalgfg.gfglock"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (releaseKeystore != null) {
            create("release") {
                storeFile = file(releaseKeystore)
                storePassword = System.getenv("GFGLOCK_ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("GFGLOCK_ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("GFGLOCK_ANDROID_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            if (releaseKeystore != null) signingConfig = signingConfigs.getByName("release")
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // The batch tests decrypt files made by the desktop (the :format vectors).
    sourceSets["test"].resources.srcDir("../format/src/test/resources")
    sourceSets["androidTest"].assets.srcDir("../format/src/test/resources")

    buildFeatures {
        compose = true
        // The debug-only "Force simple effects" switch reads BuildConfig.DEBUG.
        buildConfig = true
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation(project(":argon2"))
    implementation(project(":kit"))
    implementation(libs.androidx.core.splashscreen)
    implementation(libs.core.ktx)
    implementation(libs.activity.compose)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.material3)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.coroutines.android)
    implementation(libs.lifecycle.viewmodel.compose)
    implementation(libs.lifecycle.runtime.compose)
    implementation(libs.lifecycle.service)
    implementation(libs.biometric)
    // biometric 1.1.0 brings an old FragmentActivity that refuses the Activity Result API's request codes.
    implementation(libs.fragment)
    debugImplementation(libs.compose.ui.tooling)
    testImplementation(libs.junit4)
    testImplementation(libs.kotlin.test.junit4)
    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.junit)
}
