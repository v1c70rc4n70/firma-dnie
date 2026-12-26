plugins { id("com.android.application") }

val raiz: File = rootDir.parentFile

// La misma interfaz que en el ordenador; solo se le antepone movil.js, que cambia el servidor local por el puente.
val prepararWeb = tasks.register<Sync>("prepararWeb") {
    from(raiz.resolve("firma_dnie/web")) {
        filesMatching("index.html") {
            filter { l ->
                l.replace("<html lang=\"es\">", "<html lang=\"es\" class=\"movil\">").replace("<script src=\"pdf_imagen.js\"", "<link rel=\"stylesheet\" href=\"movil.css\">\n<script src=\"movil.js\" defer></script>\n<script src=\"pdf_imagen.js\"")
            }
        }
    }
    from("src/main/web")
    from(raiz.resolve("firma_dnie/raices")) { into("raices") }
    into(layout.buildDirectory.dir("generados/web"))
    val catalogo = raiz.resolve("firma_dnie/catalogo.py")
    inputs.file(catalogo)
    val destino = layout.buildDirectory.file("generados/web/datos.json")
    doLast {
        val p = ProcessBuilder("python3", "-I", "-c",
            "import json, runpy, sys; c = runpy.run_path(sys.argv[1]); print(json.dumps({k.lower(): c[k] for k in ('ORGANISMOS', 'COMUNIDADES', 'OFICIALES')}))",
            catalogo.path).redirectError(ProcessBuilder.Redirect.INHERIT).start()
        val json = p.inputStream.readBytes()
        check(p.waitFor() == 0) { "No se pudo leer catalogo.py (hace falta python3)" }
        destino.get().asFile.writeBytes(json)
        val html = destino.get().asFile.resolveSibling("index.html").readText()
        check("movil.js" in html && "class=\"movil\"" in html) { "index.html ha cambiado: la interfaz del móvil no se carga" }
    }
}

android {
    namespace = "app.firmadnie"
    compileSdk = 36
    defaultConfig {
        applicationId = "app.firmadnie"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
    }
    buildFeatures { buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    sourceSets["main"].java.directories.add(rootDir.resolve("jmulticard-fuente/jmulticard-android/src/main/java").path)
    sourceSets["main"].assets.directories.add(layout.buildDirectory.dir("generados/web").get().asFile.path)
    packaging { resources.excludes += setOf("META-INF/versions/**", "META-INF/*.md", "META-INF/LICENSE*", "META-INF/NOTICE*") }
    testOptions.unitTests.isReturnDefaultValues = true
    lint { checkReleaseBuilds = false }
}
tasks.named("preBuild") { dependsOn(prepararWeb) }
tasks.withType<Test> { systemProperty("web", layout.buildDirectory.dir("generados/web").get().asFile.path); outputs.upToDateWhen { false } }

dependencies {
    implementation(project(":jmulticard"))
    implementation("com.tom-roush:pdfbox-android:2.0.27.0") { exclude(group = "org.bouncycastle") }
    implementation("com.google.zxing:core:3.6.0")
    implementation("androidx.core:core:1.16.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20250517")
}
