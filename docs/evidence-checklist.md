# Liste de contrôle des preuves et captures d'écran — Code 212

Ce document répertorie les captures d'écran et preuves **manquantes** à collecter manuellement avant la remise finale de `docs/rapport-final-code212.pdf`, ainsi que les preuves **déjà présentes** dans le dépôt.

> **Rappel :** Aucune capture d'écran (`.png`, `.jpg`, etc.) ni l'énoncé PDF officiel ne sont présents dans le dépôt `reservations-code212`. Aucune fausse capture ni sortie terminal fictive n'a été générée dans le rapport.

---

## 1. Informations administratives à compléter (page de garde)

- [ ] **Énoncé officiel PDF** : vérifier la conformité des critères d'évaluation et de la grille de notation (fichier absent du dépôt).
- [ ] **Année universitaire** sur la page de garde (placeholder actuel dans le rapport).
- [ ] **Noms complets et numéros Apogée / CNE des étudiants** (seuls les pseudos/noms Git `Abdelghani` et `zakaria tabati` sont visibles dans `git log`).

---

## 2. Captures obligatoires à réaliser manuellement

| ID | Chantier | Capture à prendre | Action / Commande | Ce que la capture doit prouver | Type | Statut |
| :-: | :--- | :--- | :--- | :--- | :--- | :-: |
| **1.1** | Chantier 01 | Jenkins rouge (test/migration en échec) | Introduire une erreur SQL temporaire dans `V1__create_submissions.sql`, lancer le job Jenkins | Échec à l'étape *Tests et migration PostgreSQL*, blocage des étapes suivantes, rapport JUnit publié | Réel (Jenkins) | ☐ Manquante |
| **1.2** | Chantier 01 | Jenkins vert (après correction) | Rétablir `V1__create_submissions.sql` et relancer le même job Jenkins | `6/6` `JdbcSubmissionRepositoryTest` + `8/8` `ServiceReservationsTest` réussis avec numéro de build et SHA | Réel (Jenkins) | ☐ Manquante |
| **2.1** | Chantier 02 | Pact incompatible (rouge) | Cocher `SIMULATE_MISSING_COMMIT=true` dans Jenkins (ou lancer `mvn -B -Ppact-missing-commit clean verify`) | Rejet du fournisseur omettant le champ `commit` ; étape `Promotion (simulation)` non exécutée | Réel / simulé | ☐ Manquante |
| **2.2** | Chantier 02 | Pact compatible (vert) | Décocher `SIMULATE_MISSING_COMMIT` et relancer le job Jenkins | Vérification réussie du contrat `target/pacts/submission-service-build-result-provider.json` et passage à la suite | Réel | ☐ Manquante |
| **3.1** | Chantier 03 | SBOM + provenance locale acceptée | Exécuter Jenkins avec `SIMULATE_DIFFERENT_IMAGE=false` | Artefacts archivés (`target/bom.json`, `target/provenance.json`), `docker-image-id` local, SHA-256 du SBOM et log `Identité locale vérifiée` | Simulé / local | ☐ Manquante |
| **3.2** | Chantier 03 | Refus d'image altérée | Exécuter Jenkins avec `SIMULATE_DIFFERENT_IMAGE=true` | Échec `Refus de promotion : l'image code212/reservations:alternate ne correspond pas à l'identité attestée.` et promotion ignorée | Simulé / local | ☐ Manquante |
| **4.1** | Chantier 04 | Synchronisation Argo CD (V2 puis candidat) | Remplacer le placeholder d'image par un digest OCI réel, appliquer `argocd/recette-application.yaml`, exécuter `argocd app get reservations-recette` | État `Synced` / `Healthy`, révision Git exacte et digest `@sha256:` déployé | Réel (Argo CD) | ☐ Manquante |
| **4.2** | Chantier 04 | Rollback GitOps par `git revert` | Exécuter `git revert --no-edit HEAD && git push`, attendre la sync Argo CD, vérifier `imageID` et `curl /health` | Retour auditable à la révision/digest V2 et réponse `HTTP 200 ok` | Réel (Argo CD) | ☐ Manquante |
| **5.1** | Chantier 05 | État du Rollout et des `AnalysisRuns` | Exécuter `./chantier-05/scripts/verify-scenario.sh` après Scénario A et Scénario B | `AnalysisRun` sain (`~1,09 ms`, `Successful`) vs dégradé (`~1 502 ms`, `Failed`), `RolloutAborted`, `canary-weight: "0"` | Réel (Minikube) | ☐ Manquante |
| **5.2** | Chantier 05 | Graphique Prometheus & préservation V2 | Ouvrir Prometheus UI (`localhost:19090`) + exécuter boucle `10` requêtes `curl -sI` | Courbes V2 (`~0,96 ms`), V3 sain (`~1,09 ms`) et V3 dégradé (`~1 502 ms`) face au seuil `0,5 s`, puis `10/10` réponses `X-App-Version: v2` | Réel (Minikube) | ☐ Manquante |
| **6.1** | Chantier 06 | Exécution reproductible des scripts & tests | Lancer `python3 -m unittest discover -s chantier-06/tests -v` et `calculate_metrics.py` sur `k8s_recette_events.csv` | `12/12` tests OK, calcul `2 READY / 24h`, `leadTime.count = 0` (liens absents non fabriqués) | Local / réel | ☐ Manquante |
| **6.2** | Chantier 06 | Validation du CSV original du professeur | Dès réception : `python3 chantier-06/scripts/validate_csv.py /chemin/csv-professeur.csv --strict` | Validation réelle du jeu de données officiel du professeur (non remplacé par la fixture synthétique) | Réel (externe) | ☐ Bloqué (CSV absent) |

---

## 3. Preuves déjà présentes et vérifiées dans le dépôt

| Chantier | Fichier / Artefact | Nature | Détail vérifié |
| :--- | :--- | :--- | :--- |
| Ch. 01 | `target/surefire-reports/TEST-ma.uca.code212.submissions.JdbcSubmissionRepositoryTest.xml` | Local | 6/6 réussis (`8,470 s` actuel ; `36,995 s` snapshot initial) |
| Ch. 01 | `target/surefire-reports/TEST-ma.uca.code212.ServiceReservationsTest.xml` | Local | 8/8 réussis (`0,190 s`) |
| Ch. 02 | `target/pacts/submission-service-build-result-provider.json` | Local | Contrat Pact v3 (`sha256: 79a9b478…`) |
| Ch. 02 | `target/failsafe-reports/TEST-ma.uca.code212.buildresult.BuildResultProviderIT.xml` | Local | 1/1 réussi (`1,941 s`) |
| Ch. 03 | `target/bom.json` | Local | CycloneDX `1.6`, 9 dépendances compile/runtime (`target/provenance.json` absent) |
| Ch. 04 | `k8s/base/*`, `k8s/overlays/recette/*`, `argocd/recette-application.yaml` | Config. statique | Manifestes complets ; placeholder image volontaire ; `argocd_applications_raw.json` = `items: []` |
| Ch. 05 | `chantier-05/digests.env` | Réel (OCI local) | 3 digests `@sha256:` poussés sur `localhost:5000` |
| Ch. 05 | `chantier-06/data/actual/k8s_reservations_recette_raw.json` | Réel (cluster) | `AnalysisRuns` complets (`1,09 ms` OK vs `1 502 ms` Failed + abort + `canary-weight: "0"`) |
| Ch. 06 | `chantier-06/data/actual/*`, `chantier-06/reports/*` | Réel / local / synthétique | Git (8 commits), K8s (5 révisions), Maven benchmark (`+4,26 %`, SBOM parity OK), offline rejeté, fixture synthétique (`13 min`) |
| Ch. 06 | `chantier-06/tests/test_delivery_metrics.py` | Local | 12/12 tests `unittest` exécutés et réussis (`0,017 s`) |
| Visuels | `docs/diagrams/*.svg` (5 fichiers) | Données réelles | Schémas architecture, flux V1→V2→V3, latences Ch. 05, timeline K8s et benchmark Maven (≠ captures d'écran UI) |

---

## 4. Règles à respecter avant remise

1. Ne jamais remplacer les encadrés `[CAPTURE REQUISE]` par des sorties simulées ou inventées.
2. Remplacer chaque capture dans `docs/rapport-final-code212.md` par la vraie image enregistrée dans `docs/screenshots/`, puis régénérer le PDF.
3. Si un élément reste non réalisable (ex. serveur Jenkins ou CSV professeur indisponible), conserver la mention explicite de limitation.
