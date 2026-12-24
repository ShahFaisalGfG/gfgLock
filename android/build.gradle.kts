// gfgLock for Android: :format (the file and vault formats, pure Kotlin), :argon2 (native
// Argon2id), and :app (the Compose app). The desktop app in the folder above is the reference for
// every format; scripts/make_test_vectors.py writes the vectors :format is tested against.
plugins {
    alias(libs.plugins.android.application) apply false
    alias(libs.plugins.android.library) apply false
    alias(libs.plugins.kotlin.jvm) apply false
    alias(libs.plugins.kotlin.android) apply false
    alias(libs.plugins.kotlin.compose) apply false
}
