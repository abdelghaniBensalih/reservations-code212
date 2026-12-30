pipeline {
    agent any

    parameters {
        booleanParam(
            name: 'SIMULATE_MISSING_COMMIT',
            defaultValue: false,
            description: 'Simuler un fournisseur Pact qui omet le champ commit'
        ),
        booleanParam(
            name: 'SIMULATE_DIFFERENT_IMAGE',
            defaultValue: false,
            description: 'Vérifier une image locale différente de celle attestée'
        )
    }

    options {
        skipDefaultCheckout()
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Tests et migration PostgreSQL') {
            steps {
                script {
                    if (params.SIMULATE_MISSING_COMMIT) {
                        sh 'mvn -B -Ppact-missing-commit clean verify'
                    } else {
                        sh 'mvn -B clean verify'
                    }
                }
            }
            post {
                always {
                    junit testResults: 'target/**/TEST-*.xml'
                    archiveArtifacts artifacts: 'target/pacts/*.json', allowEmptyArchive: true
                }
            }
        }

        stage('Image, SBOM et provenance locale') {
            steps {
                script {
                    def commit = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
                    def image = "code212/reservations:${commit}"
                    sh "docker build --tag '${image}' ."

                    if (params.SIMULATE_DIFFERENT_IMAGE) {
                        sh "docker build --label code212.provenance.demo=alternate --tag 'code212/reservations:alternate' ."
                    }

                    def expectedImageId = sh(
                        script: "docker image inspect --format='{{.Id}}' '${image}'",
                        returnStdout: true
                    ).trim()
                    def sbomSha256 = sh(
                        script: 'sha256sum target/bom.json | cut -d " " -f 1',
                        returnStdout: true
                    ).trim()
                    def provenance = [
                        schemaVersion: 1,
                        project: 'code212',
                        commit: commit,
                        buildNumber: env.BUILD_NUMBER,
                        image: image,
                        imageIdentityType: 'docker-image-id (local; not a registry manifest digest)',
                        imageIdentity: expectedImageId,
                        sbomFile: 'target/bom.json',
                        sbomScope: 'Maven compile/runtime dependencies for the JAR; excludes test dependencies and base-image OS packages',
                        sbomSha256: sbomSha256
                    ]
                    writeFile(
                        file: 'target/provenance.json',
                        text: groovy.json.JsonOutput.prettyPrint(
                            groovy.json.JsonOutput.toJson(provenance)
                        )
                    )

                    def verificationImage = params.SIMULATE_DIFFERENT_IMAGE
                        ? 'code212/reservations:alternate'
                        : image
                    def actualImageId = sh(
                        script: "docker image inspect --format='{{.Id}}' '${verificationImage}'",
                        returnStdout: true
                    ).trim()
                    if (actualImageId != expectedImageId) {
                        error("Refus de promotion : l'image ${verificationImage} ne correspond pas à l'identité attestée.")
                    }
                    echo "Identité locale vérifiée : ${actualImageId}"
                }
            }
            post {
                always {
                    archiveArtifacts artifacts: 'target/bom.json,target/provenance.json',
                        allowEmptyArchive: true,
                        fingerprint: true
                }
            }
        }

        stage('Promotion (simulation)') {
            steps {
                echo 'Contrat et identité d’image vérifiés : la promotion peut continuer.'
            }
        }
    }
}
