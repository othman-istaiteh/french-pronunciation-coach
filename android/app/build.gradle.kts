plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

val made = rootProject.file("made") // filled by prepare.py
check(made.resolve("assets/models/recogniser.onnx").exists()) { "First run: uv run --group android android/prepare.py" }

android {
    namespace = "coach.french.pronunciation"
    compileSdk = 36
    ndkVersion = "28.2.13676358"
    defaultConfig {
        applicationId = namespace
        minSdk = 26 // Android 8
        targetSdk = 36
        versionCode = 1
        versionName = "1.0"
        ndk {
            // Phones, and the emulator that tests the app.
            abiFilters += if (project.hasProperty("emulator")) "x86_64" else "arm64-v8a"
        }
        externalNativeBuild {
            cmake { arguments += "-DCMAKE_BUILD_TYPE=Release" }
        }
    }
    // The same key each time, or a phone refuses to update the app. Without it, Android makes a new one.
    System.getenv("ANDROID_KEY_FILE")?.let { signingConfigs.getByName("debug").storeFile = file(it) }
    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = "3.31.6"
        }
    }
    sourceSets["main"].assets.srcDir(made.resolve("assets"))
    androidResources {
        noCompress += "onnx" // it does not get smaller, and this makes the first start faster
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        pip {
            // fastapi: the last versions that work without the compiled part of pydantic, which has no build for Android.
            install("fastapi==0.125.0")
            install("pydantic==1.10.27")
            install("uvicorn==0.58.0")
            install("numpy==1.26.2")
        }
    }
    sourceSets.getByName("main") { srcDir(made.resolve("python")) }
}

dependencies {
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
}
