pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
        // MuPDF (the same rendering engine desktop reed uses through PyMuPDF)
        maven("https://maven.ghostscript.com") { content { includeGroup("com.artifex.mupdf") } }
    }
}

rootProject.name = "reed"
include(":app")
