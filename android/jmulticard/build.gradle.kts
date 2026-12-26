// Biblioteca oficial jMulticard (submódulo fijado) sin su copia de BouncyCastle: se usa una sola, la publicada.
plugins { `java-library` }

val fuente = rootDir.resolve("jmulticard-fuente")
val copiar = tasks.register<Sync>("copiarFuentes") {
    doFirst { check(fuente.resolve("pom.xml").exists()) { "Falta jMulticard: git submodule update --init" } }
    from(fuente.resolve("jmulticard/src/main/java"))
    from(fuente.resolve("jmulticard/src/main/resources"))
    from(fuente.resolve("jmulticard-crypto/src/main/java")) { exclude("org/bouncycastle/**") }
    into(layout.buildDirectory.dir("fuentes"))
    // jMulticard 2.1 borra de un conjunto mientras lo recorre: falla según el orden de los certificados de la tarjeta.
    val malo = "for (final String alias : this.aliases) {"
    var arreglos = 0
    doFirst { arreglos = 0 }
    filesMatching("**/card/dnie/Dnie.java") {
        filter { l -> if (malo in l) { arreglos++; l.replace("this.aliases", "new HashSet<>(this.aliases)") } else l }
    }
    doLast { check(arreglos == 1) { "Dnie.java ha cambiado: revisa el arreglo de hideCertsWithoutKey" } }
}
sourceSets.main {
    java.srcDir(copiar)
    resources.srcDir(copiar)
    resources.exclude("**/*.java")
}
java { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
tasks.withType<JavaCompile> { options.encoding = "UTF-8"; options.compilerArgs.add("-nowarn") }
dependencies { api("org.bouncycastle:bcpkix-jdk18on:1.87") }
