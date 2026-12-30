pipeline {
    agent any

    parameters {
        booleanParam(
            name: 'SIMULATE_MISSING_COMMIT',
            defaultValue: false,
            description: 'Simuler un fournisseur Pact qui omet le champ commit'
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

        stage('Promotion (simulation)') {
            steps {
                echo 'Contrat vérifié : la promotion peut continuer.'
            }
        }
    }
}
