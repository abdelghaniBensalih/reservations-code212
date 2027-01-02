# Registre des preuves et périmètre de vérification — Code 212

Ce registre présente les sources effectivement disponibles pour étayer le rapport, ainsi que les limites à garder à l'esprit lors de son évaluation. Les captures d'écran sont complémentaires : les rapports de tests, snapshots et artefacts structurés restent les sources de référence lorsqu'ils sont disponibles.

## 1. Éléments administratifs

- L'énoncé PDF officiel n'est pas présent dans le dépôt ; la conformité à sa grille d'évaluation n'a donc pas été vérifiée.
- Les trois auteurs affichés sur la page de garde sont Abdelghani Bensalih, Zakariya Tabati et Mohamed Aymane BOUHMOUCH. L'année universitaire indiquée est 2026–2027.

## 2. Sources présentes dans le dépôt

| Chantier | Source | Nature | Ce qu'elle étaye |
| :--- | :--- | :--- | :--- |
| 01 | `target/surefire-reports/TEST-ma.uca.code212.submissions.JdbcSubmissionRepositoryTest.xml` | Rapport de test local | 6 tests JDBC/Testcontainers réussis dans l'exécution archivée |
| 01 | `target/surefire-reports/TEST-ma.uca.code212.ServiceReservationsTest.xml` | Rapport de test local | 8 tests métier réussis dans l'exécution archivée |
| 01 | `docs/screenshots/WhatsApp Image 2027-01-01 at 22.23.14.jpeg` | Capture de terminal local | Échec de migration Flyway avec erreur SQL et `BUILD FAILURE` |
| 01 | `docs/screenshots/WhatsApp Image 2027-01-01 at 22.23.14 (1).jpeg` et `(3).jpeg` | Captures de terminal locales | Migration et exécution Maven réussies ; ces captures ne sont pas des journaux Jenkins |
| 02 | `target/pacts/submission-service-build-result-provider.json` | Artefact Pact | Contrat consommateur/fournisseur généré |
| 02 | `target/failsafe-reports/TEST-ma.uca.code212.buildresult.BuildResultProviderIT.xml` | Rapport de test local | 1 test de vérification du fournisseur réussi |
| 02 | `docs/screenshots/WhatsApp Image 2027-01-01 at 22.23.14 (2).jpeg` | Capture de terminal locale | Vérification Pact compatible réussie ; ce n'est pas un build Jenkins |
| 03 | `target/bom.json` | Artefact généré localement | SBOM CycloneDX 1.6 avec 9 dépendances compile/runtime |
| 03 | `Jenkinsfile` | Configuration déclarative | Étapes CI prévues ; ne constitue pas un journal d'exécution |
| 04 | `k8s/base/`, `k8s/overlays/recette/`, `argocd/recette-application.yaml` | Configuration déclarative | Ressources Kubernetes et application Argo CD décrites dans Git |
| 04 | `chantier-06/data/actual/argocd_applications_raw.json` | Snapshot de cluster | `items: []` ; aucune Application Argo CD synchronisée n'est attestée dans ce snapshot |
| 05 | `chantier-05/digests.env` | Données du registre OCI local | Digests des images V2, V3 saine et V3 dégradée |
| 05 | `chantier-06/data/actual/k8s_reservations_recette_raw.json` | Snapshot réel du cluster | Événements Rollout/AnalysisRun, échec du candidat dégradé et état de V2 consignés |
| 05 | `docs/diagrams/chantier-05-latency.svg` | Figure générée à partir des données | Comparaison des latences et scénarios ; ce n'est pas une capture de l'interface Prometheus |
| 06 | `chantier-06/tests/test_delivery_metrics.py` | Tests Python | Tests unitaires de validation et calcul des métriques |
| 06 | `chantier-06/data/actual/`, `chantier-06/reports/` | Exports et rapports | Événements Git/Kubernetes, métriques, benchmarks et fixture synthétique séparée |
| Visuels | `docs/diagrams/*.svg` | Figures du rapport | Architecture, flux, métriques Rollouts, chronologie Kubernetes et benchmark Maven |
| Mise en page | `docs/rapport-final-code212-cover.html`, `docs/rapport-final-code212.css` | Sources de rendu | Couverture académique et styles d'impression utilisés pour le PDF |

## 3. Limites d'interprétation

- Les tests Maven/Python disponibles sont des validations locales ; ils n'attestent pas l'exécution d'un job Jenkins.
- Le `Jenkinsfile` décrit un pipeline, mais aucun journal ou export de build Jenkins n'est archivé.
- Les fichiers Argo CD sont des manifestes déclaratifs. Le snapshot disponible ne montre aucune Application active ; aucune synchronisation ni rollback Argo CD n'est revendiqué.
- Les données du Chantier 05 proviennent des snapshots Kubernetes et des `AnalysisRun`. Aucune capture d'écran de l'interface Prometheus n'est fournie.
- Le CSV original de l'enseignant est absent. La fixture `synthetic_validation_example.csv` valide le fonctionnement logiciel uniquement et ne remplace pas ce jeu de données.
- Le `Lead Time` réel `commit → READY` n'est pas calculable à partir des événements Kubernetes disponibles, faute de liens vérifiés entre commits, builds et déploiements.

## 4. Éléments à compléter si les sources deviennent disponibles

- Ajouter l'énoncé officiel et vérifier chaque critère d'évaluation.
- Compléter les informations administratives de la page de garde.
- Si Jenkins et Argo CD sont exécutés ultérieurement, archiver leurs sorties ou rapports et mettre à jour le statut des preuves correspondantes.
- Valider le CSV enseignant original avec `chantier-06/scripts/validate_csv.py --strict` lorsqu'il sera fourni.

Ne pas assimiler une configuration déclarative, une simulation ou une fixture synthétique à une exécution réelle. Lorsqu'une source est absente, la limite doit rester explicitement mentionnée.

## 5. Régénérer le PDF

Depuis `docs/`, produire d'abord le HTML avec Pandoc, puis l'imprimer en PDF avec Chrome headless :

```powershell
pandoc --from=markdown+raw_html --to=html5 --standalone `
  --css=rapport-final-code212.css `
  --include-before-body=rapport-final-code212-cover.html `
  --resource-path=".;diagrams;screenshots" `
  --metadata "pagetitle=Rapport final - Code 212 Projets" `
  --output=rapport-final-code212.html rapport-final-code212.md

$profile = Join-Path $env:TEMP ("code212-pdf-" + [guid]::NewGuid().ToString("N"))
$htmlUri = ([uri](Resolve-Path .\rapport-final-code212.html).Path).AbsoluteUri
& "C:\Program Files\Google\Chrome\Application\chrome.exe" `
  --headless --disable-gpu --no-pdf-header-footer `
  "--user-data-dir=$profile" `
  "--print-to-pdf=rapport-final-code212.pdf" $htmlUri
```
