# Rapport final — Code 212 Projets : Du dépôt Git au Product Label

**PROJET DE CLASSE 02 – INGÉNIERIE LOGICIELLE**  
**Établissement :** ENSA Marrakech – Génie Informatique  
**Encadrant :** BOUARIFI Walid  
**Année universitaire :** 2026–2027  
**Auteurs / contributeurs :** Abdelghani Bensalih, Zakariya Tabati et Mohamed Aymane BOUHMOUCH  
**Dépôt Git :** `reservations-code212` (`https://github.com/abdelghaniBensalih/reservations-code212.git`)  
**Commit de référence pour l'audit technique :** `f7533445d144a1a29ec15b38923f42f6bd6b9fee` (merge PR #3, Chantier 06)  
**Date de mise à jour du rapport :** 2 janvier 2027

> **Méthodologie et périmètre des preuves.** Les résultats sont appuyés par les rapports de tests, manifestes, exports et snapshots référencés dans le dépôt. Les captures des sections 3 et 4 documentent des exécutions locales Maven ; elles ne sont pas des captures Jenkins. Les états Argo CD et les analyses de progressive delivery sont présentés à partir des snapshots disponibles, en distinguant les ressources déclarées des opérations réellement observées. L'énoncé officiel du projet n'étant pas disponible dans le workspace, la conformité à sa grille d'évaluation n'a pas pu être vérifiée. Le détail des sources et limites est récapitulé dans [evidence-checklist.md](evidence-checklist.md).

---

## Table des matières

1. [Introduction](#1-introduction)
2. [Architecture et environnement expérimental](#2-architecture-et-environnement-expérimental)
3. [Chantier 01 – Persistance et tests avec PostgreSQL](#3-chantier-01--persistance-et-tests-avec-postgresql)
4. [Chantier 02 – Vérification du contrat de build](#4-chantier-02--vérification-du-contrat-de-build)
5. [Chantier 03 – Provenance et intégrité de l'image](#5-chantier-03--provenance-et-intégrité-de-limage)
6. [Chantier 04 – Déploiement GitOps et restauration](#6-chantier-04--déploiement-gitops-et-restauration)
7. [Chantier 05 – Progressive Delivery](#7-chantier-05--progressive-delivery)
8. [Chantier 06 – Mesure des performances de livraison](#8-chantier-06--mesure-des-performances-de-livraison)
9. [Flux de bout en bout : V1, V2 et V3](#9-flux-de-bout-en-bout--v1-v2-et-v3)
10. [Conclusion](#10-conclusion)
11. [Annexes](#annexes)

---

## 1. Introduction

### 1.1 Contexte et problématique

Le projet **Code 212 – Réservation de matériel** consiste à livrer un service Java 17 de gestion de catalogue et de réservations de créneaux (`CAM-01`, `VR-01`, `3D-01`) à travers une chaîne d'ingénierie logicielle structurée en six chantiers. Au-delà du code métier lui-même, le problème central est celui de la **fiabilité et de la traçabilité** : comment garantir qu'un artefact déployé en environnement de recette provient exactement du commit Git vérifié, a passé ses tests de persistance et son contrat d'interface, possède une identité d'image contrôlée, résiste à une dégradation en cours de déploiement, et permet de mesurer objectivement la performance de livraison ?

### 1.2 Objectif : du commit Git au Product Label

L'objectif est d'établir une chaîne vérifiable reliant :

1. Un **commit Git** identifié par son SHA (`40` ou `64` caractères hexadécimaux) ;
2. Un **build CI** validé (tests unitaires, migration Flyway sur PostgreSQL, contrat Pact) ;
3. Une **image conteneurisée** accompagnée d'un SBOM CycloneDX et d'une preuve d'identité (`docker-image-id` local ou digest OCI `@sha256:...`) ;
4. Un **déploiement GitOps en recette** contrôlé par sondes de santé et analysé progressivement (canary + métriques Prometheus) ;
5. Un **Product Label** attribué uniquement à une version `READY` vérifiée, rattaché à son SHA et à son digest immuable.

### 1.3 Cycle de vie V1 → V2 → V3

Le flux de référence suit trois versions :

- **V1** : soumission initiale en échec de validation (statut cible `TO_FIX`). L'échec SQL est observé en local ; le blocage correspondant est configuré dans le pipeline, mais aucun build Jenkins n'est archivé ;
- **V2** : soumission corrigée et validée localement par les tests et le contrat (`VERIFIED`). Une image identifiée par digest a ensuite atteint `READY` en recette ; le lien vérifié entre ce digest et un build Jenkins/SHA n'est pas disponible ;
- **V3** : scénario de dégradation contrôlée (latence artificielle de `1 500 ms` sur les routes métier) provoquant l'échec de l'analyse canary, l'abandon automatique du déploiement (`DEPLOY_FAILED`) et la préservation de V2.

---

## 2. Architecture et environnement expérimental

### 2.1 Vue d'ensemble et séparation des environnements

Le dépôt `reservations-code212` sépare strictement les chantiers : les chantiers 01 à 03 résident à la racine (`src/`, `pom.xml`, `Dockerfile`, `Jenkinsfile`), le chantier 04 dans `k8s/base`, `k8s/overlays/recette` et `argocd/recette-application.yaml`, le chantier 05 dans `chantier-05/` et `k8s/chantier-05/` (sans modifier le JAR de base), et le chantier 06 dans `chantier-06/` (scripts Python 3 stdlib isolés).

![Architecture réelle du projet Code 212](diagrams/architecture-code212.svg)
*Figure 1 — Architecture réelle implémentée dans `reservations-code212` (schéma généré à partir du dépôt et des snapshots réels). Les badges distinguent ce qui est vérifié sur cluster, exécuté localement, déclaratif/simulé ou non synchronisé.*

Trois environnements distincts sont utilisés :

- **Développement local** : poste Linux avec OpenJDK 21 (compilation cible `--release 17`), Apache Maven `3.8.7`, Docker (Testcontainers `postgres:16-alpine`), Python `3.12.3` et Git.
- **Intégration continue (CI Jenkins)** : décrite de façon déclarative dans `Jenkinsfile` (avec paramètres `SIMULATE_MISSING_COMMIT` et `SIMULATE_DIFFERENT_IMAGE`). **Jenkins n'est pas installé localement** et aucun journal ni export d'exécution Jenkins n'est présent dans le dépôt.
- **Recette Kubernetes (Minikube)** : cluster local exécutant le namespace `reservations-recette` avec registre OCI interne (`localhost:5000`), Argo Rollouts `v1.11.0`, NGINX Ingress `v1.15.1` et Prometheus `v3.17.0` (`kube-prometheus-stack-96.14.0`). Argo CD est présent dans le cluster selon la documentation du chantier 05, mais `argocd_applications_raw.json` ne contient **aucune** ressource `Application` (`items: []`).

### 2.2 Stack technique et versions vérifiées

| Composant | Version vérifiée | Rôle dans le projet | Source de vérification |
| :--- | :--- | :--- | :--- |
| Java (cible / runtime image) | `17` (`eclipse-temurin:17-jre`) | Service HTTP JDK pur (`HttpServer`), sans Spring Boot | `pom.xml`, `Dockerfile` |
| JDK local (audit/benchmark) | `openjdk 21.0.13.1` (2026-11-17) | Compilation `--release 17`, exécution tests et benchmarks | `maven_benchmark_meta.json` |
| Apache Maven | `3.8.7` (README : `3.9+` recommandé) | Build, Surefire `3.5.2`, Failsafe `3.5.2`, JAR `3.4.2` | `maven_benchmark_meta.json`, `pom.xml` |
| JUnit Jupiter | `5.11.4` | Tests unitaires et d'intégration | `pom.xml` |
| PostgreSQL / JDBC | `postgres:16-alpine` / driver `42.7.5` | Persistance des soumissions en test via Testcontainers | `JdbcSubmissionRepositoryTest.java`, `pom.xml` |
| Flyway | `10.20.1` (`core` + `database-postgresql`) | Migration SQL `V1__create_submissions.sql` | `pom.xml`, `SubmissionDatabase.java` |
| Testcontainers | `1.21.4` | PostgreSQL éphémère en CI/local | `pom.xml` |
| Pact JVM | `4.6.17` (Pact Spec `3.0.0`) | Contrat consommateur/fournisseur `/build-result` | `pom.xml`, `target/pacts/*.json` |
| Jackson Databind | `2.18.2` | Désérialisation JSON de `BuildResult` | `pom.xml`, `BuildResultClient.java` |
| CycloneDX Maven Plugin | `2.9.1` (schéma `1.6`) | Génération de `target/bom.json` (compile + runtime) | `pom.xml`, `target/bom.json` |
| Docker / Registre OCI | Local + `localhost:5000` (Minikube) | Construction d'images et stockage digests `@sha256:` | `Jenkinsfile`, `chantier-05/digests.env` |
| Kubernetes / Kustomize | Client `v1.34.13`, Server `v1.37.0`, Kustomize `v5.7.1` | Orchestration recette et overlays déclaratifs | `kubectl_version.json` |
| Argo CD | Installé (0 `Application` active) | Manifestes GitOps (`argocd/*.yaml`), non synchronisés | `argocd_applications_raw.json` |
| Argo Rollouts | `v1.11.0` | Progressive delivery, `AnalysisRun`, abort auto | `docs/chantier-05-progressive-delivery.md` |
| NGINX Ingress Controller | `v1.15.1` | Routage `reservations.recette.local` et split canary | `docs/chantier-05-progressive-delivery.md` |
| Prometheus | `v3.17.0` (`kube-prometheus-stack-96.14.0`) | Scraping `/metrics` (10 s) et requêtes PromQL | `docs/chantier-05-progressive-delivery.md` |
| Python | `3.12.3` (bibliothèque standard) | Scripts Chantier 06 (validation, exports, benchmarks) | Exécution directe des tests unitaires |

---

## 3. Chantier 01 – Persistance et tests avec PostgreSQL

### 3.1 Modèle de persistance et migration Flyway

L'application métier (`ServiceReservations` / `Reservation`) gère en mémoire le catalogue et la prévention de chevauchement horaire sur `GET /materiels`, `GET /reservations` et `GET /health`. Pour la traçabilité de livraison, le package `ma.uca.code212.submissions` implémente la persistance JDBC des soumissions dans PostgreSQL.

La migration Flyway `src/main/resources/db/migration/V1__create_submissions.sql` crée la table `submissions` avec cinq contraintes d'intégrité côté base de données :

- `submissions_project_revision_unique` : unicité du couple `(project, revision)` ;
- `submissions_commit_sha_format` : regex `^[0-9a-f]{40}([0-9a-f]{24})?$` (SHA-1 ou SHA-256 en minuscules) ;
- `submissions_status_valid` : énumération stricte `{VERIFYING, TO_FIX, VERIFIED, DEPLOYING, READY, DEPLOY_FAILED}` ;
- `submissions_build_number_positive` : `build_number IS NULL OR build_number > 0` ;
- `submissions_image_digest_format` : `image_digest IS NULL OR image_digest ~ '^sha256:[0-9a-f]{64}$'`.

Les colonnes `created_at` et `updated_at` utilisent `TIMESTAMPTZ` avec valeur par défaut `CURRENT_TIMESTAMP`. `SubmissionDatabase` configure `PGSimpleDataSource` et exécute `Flyway.configure().locations("classpath:db/migration").load().migrate()`.

### 3.2 Comportement transactionnel de `JdbcSubmissionRepository`

Le `record` Java `Submission` duplique les validations de format avant tout accès SQL. Dans `JdbcSubmissionRepository.recordBuildResult(...)`, la mise à jour s'exécute dans une transaction explicite avec verrou pessimiste `SELECT ... FOR UPDATE` (`findForUpdate`) garantissant :

- **Refus d'une soumission inexistante** (`IllegalArgumentException`) ;
- **Refus d'un SHA incohérent** (`!current.commitSha().equals(requested.commitSha())` → `IllegalArgumentException`) ;
- **Verrouillage des états terminaux/déploiement** : seuls `VERIFYING`, `TO_FIX` et `VERIFIED` acceptent un résultat de build (`IllegalStateException` sinon) ;
- **Rejet d'un build antérieur** (`buildNumber < current.buildNumber()` → `IllegalStateException`) ;
- **Idempotence stricte** : répéter le même `(buildNumber, status, imageDigest)` renvoie l'enregistrement courant sans erreur, tandis qu'un résultat contradictoire pour le même `buildNumber` lève `IllegalStateException`.

### 3.3 Tests PostgreSQL/Testcontainers et résultats observés

La classe `JdbcSubmissionRepositoryTest` démarre un conteneur éphémère `postgres:16-alpine` via `@Testcontainers`, applique Flyway dans `@BeforeAll`, puis vide la table (`TRUNCATE TABLE submissions`) avant chaque test. Les **6 tests** couvrent la coexistence de révisions (`V1`/`V2`), le rejet du doublon `(project, revision)`, le rejet d'un résultat pour un autre commit, la persistance + réessai idempotent, le rejet d'un réessai contradictoire et la vérification de `flyway_schema_history`.

Résultats vérifiés localement dans `target/surefire-reports/` (exécution `mvn -B clean verify`, `16/16` tests réussis) :

- `ServiceReservationsTest` : **8 tests**, 0 échec, 0 erreur (`0,190 s`) ;
- `JdbcSubmissionRepositoryTest` : **6 tests**, 0 échec, 0 erreur (`8,470 s` ; `36,995 s` dans le snapshot pré-benchmark `maven_initial_build_metadata.json`).

**Blocage CI prévu** : dans `Jenkinsfile`, l'étape `Tests et migration PostgreSQL` exécute `mvn -B clean verify` et publie systématiquement les rapports JUnit (`post { always { junit 'target/**/TEST-*.xml' } }`). Comme documenté dans `README.md`, introduire une erreur SQL dans la migration provoque un échec rouge bloquant la suite du pipeline. **Aucun rapport Jenkins rouge ni vert n'est archivé dans le dépôt** : seuls les rapports XML locaux verts existent.

**Capture disponible — Chantier 01 · Échec local**

![Échec Maven provoqué par une erreur de syntaxe SQL](<screenshots/WhatsApp Image 2027-01-01 at 22.23.14.jpeg>)
*La migration Flyway échoue avec `SQLState 42601` sur `V1__create_submissions.sql` ; Maven affiche `Tests run: 9, Failures: 0, Errors: 1` puis `BUILD FAILURE`. Cette capture prouve le mécanisme de blocage en exécution locale, mais pas un build Jenkins réel.*

**Captures disponibles — Chantier 01 · Validation locale**

![Flyway réussit et les tests PostgreSQL passent](<screenshots/WhatsApp Image 2027-01-01 at 22.23.14 (3).jpeg>)
*Dans cette sortie locale, Flyway applique la version `1`, les `6` tests `JdbcSubmissionRepositoryTest` passent et Maven construit le JAR ; le résumé affiché indique `15` tests sans échec. Il s'agit d'une exécution distincte des résultats de référence `16/16` de l'Annexe B.*

![Résultat Maven vert avec build JAR réussi](<screenshots/WhatsApp Image 2027-01-01 at 22.23.14 (1).jpeg>)
*Extrait d'une exécution locale confirmant la migration Flyway, `14` tests réussis dans cette sortie et `BUILD SUCCESS` dans `17:42 min`. Ce compte provient de cette exécution précise ; les résultats de référence du rapport sont ceux de la suite complète (`16/16` tests Java) récapitulée en Annexe B.*

**Portée de la preuve.** Ces résultats démontrent le comportement de la migration et des tests en exécution locale. Le pipeline Jenkins est décrit dans le dépôt, mais aucune exécution Jenkins n'est archivée ; les captures ci-dessus ne sont donc pas présentées comme des résultats CI.

---

## 4. Chantier 02 – Vérification du contrat de build

### 4.1 Contrat consommateur/fournisseur Pact

Le chantier 02 vérifie le contrat HTTP entre deux rôles découplés :

- **Consommateur (`submission-service`)** : `BuildResultClient` appelle `GET /build-result?commit=<sha>&buildNumber=<n>` avec `Accept: application/json` et un timeout de `5 s`, puis désérialise le corps dans le `record BuildResult(String commit, int buildNumber, boolean passed)`.
- **Fournisseur (`build-result-provider`)** : `BuildResultProviderServer` (serveur `HttpServer` de test démarré sur port aléatoire) retourne HTTP `200` et le JSON attendu, ou omet volontairement le champ `commit` lorsque la propriété système `pact.provider.omitCommit=true` est active.

Le test consommateur `BuildResultConsumerPactTest` génère le contrat Pact v3 (`target/pacts/submission-service-build-result-provider.json`, SHA-256 `79a9b478c633249f450ea72d7fad650fe1ec592e35e1ac98c23b18a7618ff7fb`) :

- **État fournisseur :** `"a build result exists"` ;
- **Requête :** `GET /build-result?commit=aaaa...a&buildNumber=42` ;
- **Réponse attendue :** HTTP `200`, `Content-Type: application/json`, corps `{ "commit": "aaaa...a", "buildNumber": 42, "passed": true }` ;
- **Règles de correspondance (`matchingRules`) :** `$.buildNumber` en type `integer`, `$.passed` en type booléen (`type`), et `$.commit` en correspondance exacte sur la chaîne attendue (`stringValue`).

### 4.2 Scénarios incompatible et compatible

Pendant `mvn -B clean verify`, `maven-failsafe-plugin` exécute `BuildResultProviderIT` qui lit `target/pacts` et rejoue le contrat contre `BuildResultProviderServer` :

- **Cas incompatible (`-Ppact-missing-commit` ou `SIMULATE_MISSING_COMMIT=true` dans Jenkins)** : le fournisseur répond `{"buildNumber":42,"passed":true}` sans le champ `commit`. Failsafe échoue sur la vérification du corps JSON, le build devient rouge et l'étape suivante de construction/promotion n'est pas exécutée.
- **Cas compatible (défaut, `SIMULATE_MISSING_COMMIT=false`)** : le fournisseur renvoie les trois champs requis. Dans l'état actuel du dépôt, `BuildResultConsumerPactTest` (1/1, `1,461 s`) et `BuildResultProviderIT` (1/1, `1,941 s`) réussissent tous les deux.

### 4.3 Lien avec la promotion et distinction métier

Le contrat Pact bloque la promotion CI dès qu'un fournisseur rompt la structure attendue du résultat de build (par exemple en omettant `commit`, ce qui casserait la traçabilité Git→build). Ce contrôle d'interface est **distinct** du test métier `JdbcSubmissionRepositoryTest.rejectsBuildResultForAnotherCommit`, qui vérifie que même un message syntaxiquement conforme mais portant un **autre SHA** est refusé avant toute mise à jour en base.

**Capture disponible — Chantier 02 · Pact compatible**

![Vérification réussie du fournisseur Pact](<screenshots/WhatsApp Image 2027-01-01 at 22.23.14 (2).jpeg>)
*Le fournisseur `BuildResultProviderIT` vérifie le contrat avec `1` test exécuté, `0` échec et `0` erreur ; Maven affiche ensuite `BUILD SUCCESS`. Cette capture valide le scénario compatible, en exécution locale/Failsafe.*

**Portée de la preuve.** Le contrat compatible est étayé par le rapport Failsafe et sa capture locale. Le scénario incompatible est décrit par le profil Maven et le code du fournisseur, mais aucun rapport d'exécution correspondant n'est archivé ; il est donc présenté comme un scénario configuré, pas comme un résultat observé.

---

## 5. Chantier 03 – Provenance et intégrité de l'image

### 5.1 Image Docker, registre OCI et identité

Le `Dockerfile` racine empaquette `target/reservations-1.0.0.jar` (filtré par `.dockerignore`) sur `eclipse-temurin:17-jre`, expose le port `8080`, fixe `ENV SERVER_ADDRESS=0.0.0.0` (l'application écoutant par défaut sur `127.0.0.1` en local) et démarre `java -jar /app/reservations.jar 8080`.

> **Limitation explicite du Chantier 03 (mécanisme alternatif local).** Dans le `Jenkinsfile`, **aucun registre OCI distant n'est configuré** : le pipeline construit uniquement une image locale `code212/reservations:<commit>` et enregistre son `docker-image-id` local (`docker image inspect --format='{{.Id}}'`). Il ne s'agit **pas** d'un digest de manifeste OCI publié (`@sha256:...`). En revanche, un **vrai registre OCI local** (`localhost:5000` dans Minikube) a été déployé et alimenté avec de vrais digests de manifeste dans le cadre du Chantier 05 (section 7).

### 5.2 Génération et périmètre du SBOM CycloneDX

À la phase `package`, `cyclonedx-maven-plugin:2.9.1` exécute `makeBom` et génère `target/bom.json` (format CycloneDX `1.6`, `9` composants bibliothèques : `flyway-core`, `flyway-database-postgresql`, `jackson-dataformat-toml`, `jackson-datatype-jsr310`, `jackson-databind`, `jackson-annotations`, `jackson-core`, `postgresql`, `checker-qual`).

- **Inclus :** dépendances Maven de scopes `compile` et `runtime` du JAR `reservations-1.0.0.jar`.
- **Exclus :** dépendances de `test` (`JUnit`, `Testcontainers`, `Pact`), dépendances `provided`/`system`, et **paquets OS de l'image de base** `eclipse-temurin:17-jre`.
- **Empreintes vérifiées :** snapshot pré-benchmark (`2026-12-30T22:49:16Z`) : SHA-256 `bffcb6f797cb6a3ce72089467ba3571aa52f2c8d22bfea5fb4d5a96048ad4d36` ; état actuel après benchmark Chantier 06 (`2026-12-31T00:39:33Z`) : SHA-256 `832030ea89e873b94004365ad9381d267da7c1e5b0cff671d6eb4e7968694c50`.

### 5.3 Provenance locale et scénario de refus

Dans `Jenkinsfile`, l'étape `Image, SBOM et provenance locale` écrit `target/provenance.json` (`schemaVersion: 1`), qui lie `project` (`code212`), `commit` (`git rev-parse HEAD`), `buildNumber`, `image`, `imageIdentityType` (`"docker-image-id (local; not a registry manifest digest)"`), `imageIdentity`, `sbomFile`, `sbomScope` et `sbomSha256`. Le fichier est ensuite archivé avec `fingerprint: true`.

**État dans le dépôt :** `target/provenance.json` est **absent** localement car le pipeline Jenkins n'a pas été exécuté dans cet environnement.

**Scénario de refus (`SIMULATE_DIFFERENT_IMAGE`)** : si le paramètre est coché, `Jenkinsfile` construit une seconde image `code212/reservations:alternate` avec le label `code212.provenance.demo=alternate`, compare son ID Docker à `expectedImageId`, échoue via `error("Refus de promotion : l'image ... ne correspond pas à l'identité attestée.")` et saute l'étape `Promotion (simulation)`. Ce mécanisme constitue une **simulation locale de vérification d'intégrité** (sans signature cryptographique Cosign/SLSA).

**État des preuves.** La génération du SBOM est étayée par `target/bom.json` et son empreinte. La provenance et le refus d'une image altérée sont implémentés dans le `Jenkinsfile`, mais `target/provenance.json` et les journaux Jenkins ne sont pas présents dans les artefacts disponibles ; ces deux comportements sont donc décrits comme configurés, non comme des exécutions observées.

---

## 6. Chantier 04 – Déploiement GitOps et restauration

### 6.1 Configuration Kustomize (`base` et overlay `recette`)

Le chantier 04 définit des manifestes déclaratifs Kubernetes organisés avec Kustomize (`k8s/base` et `k8s/overlays/recette`) :

- `k8s/base/deployment.yaml` : `Deployment/reservations` (`replicas: 1`, `revisionHistoryLimit: 5`, stratégie `RollingUpdate` avec `maxUnavailable: 0` et `maxSurge: 1`), `SERVER_ADDRESS=0.0.0.0`, sondes HTTP `readinessProbe` et `livenessProbe` sur `GET /health:8080`, requêtes/limites CPU `100m/500m` et mémoire `128Mi/384Mi`, `allowPrivilegeEscalation: false` et `capabilities.drop: ["ALL"]`. *Note de sécurité :* `runAsNonRoot` n'est pas activé car le `Dockerfile` ne définit pas de directive `USER` (l'image s'exécute en root par défaut).
- `k8s/base/service.yaml` : `Service/reservations` de type `ClusterIP` exposant le port `8080`.
- `k8s/overlays/recette/namespace.yaml` et `kustomization.yaml` : namespace `reservations-recette`, label `app.kubernetes.io/env: recette`, `replicas: 1`, et un **placeholder explicite** pour l'image :
  `REPLACE_WITH_REGISTRY/code212/reservations@sha256:REPLACE_WITH_DIGEST_FROM_CHANTIER_03`.

Comme documenté dans `k8s_reservations_recette_raw.json`, ce placeholder appliqué tel quel a provoqué l'échec attendu **`Error: InvalidImageName`** (`deploy-placeholder-576f476946`, `2026-12-30T22:58:18Z`, événement `InspectFailed` à `23:08:31Z`).

### 6.2 Configuration Argo CD et état réel de synchronisation

Deux manifestes `Application` existent dans le dépôt :

- `argocd/recette-application.yaml` : suit `k8s/overlays/recette` sur la branche `main` ;
- `argocd/recette-chantier-05-application.yaml` : suit `k8s/chantier-05/overlays/recette` sur la branche `feature/chantier-05-progressive-delivery`, avec `ignoreDifferences` sur `/spec/replicas` du `Rollout` et `/spec/selector/rollouts-pod-template-hash` des services `reservations-stable` et `reservations-canary` afin d'éviter que `selfHeal` n'entre en conflit avec Argo Rollouts.

Tous deux activent `syncPolicy.automated` (`prune: true`, `selfHeal: true`) et `CreateNamespace=true`.

> **État observé.** Un manifeste `Application` YAML dans Git ne suffit pas à établir que l'application a été synchronisée. Le snapshot `chantier-06/data/actual/argocd_applications_raw.json` (issu de `kubectl -n argocd get applications -o json`) retourne une liste vide (`"items": []`). Aucune synchronisation Argo CD ni aucun historique de révision n'apparaissent dans les données disponibles.

### 6.3 Procédure de rollback GitOps et preuves disponibles

La procédure documentée dans `docs/chantier-04-gitops.md` recommande `git revert --no-edit HEAD && git push` (plutôt que `kubectl rollout undo`, qui serait annulé par `selfHeal: true`), afin de restaurer un digest V2 immuable de manière auditable via Git.

Dans le cluster réel, la **restauration vers V2** a été observée côté Argo Rollouts (`rollout-rev-3-74d5c4f75d`, `2026-12-30T23:15:09Z` → `23:15:11Z`, image V2 `@sha256:88c73515…`, `1/1 Ready`), mais **pas** via un cycle de synchronisation Argo CD.

**Portée de la preuve.** Les manifestes Kustomize et Argo CD établissent la configuration déclarative. Le snapshot des Applications ne contient aucune ressource (`items: []`) : il n'atteste donc ni synchronisation Argo CD ni rollback GitOps. La restauration V2 citée ci-dessus est observée dans les événements Argo Rollouts, et non dans un cycle Argo CD.

---

## 7. Chantier 05 – Progressive Delivery

### 7.1 Architecture Argo Rollouts, Services et instrumentation

Contrairement aux chantiers 01–04 qui restent inchangés, le chantier 05 utilise un wrapper Java 17 (`chantier-05/app/src/ma/uca/code212/canary/ProgressiveDeliveryApplication.java`) réutilisant directement `target/reservations-1.0.0.jar` afin d'exposer :

- `GET /metrics` (format texte Prometheus `0.0.4`) : `code212_app_info`, `code212_http_requests_total` et l'histogramme `code212_http_request_duration_seconds` (buckets `0.005` à `5.0`, `+Inf`) ;
- `GET /version` (JSON : `service`, `version`, `variant`, `artificialLatencyMs`) et les en-têtes `X-App-Version` / `X-App-Variant` ;
- Une latence artificielle paramétrable (`ARTIFICIAL_LATENCY_MS=1500` pour `v3-degraded`, `0` pour `v2` et `v3-healthy`) appliquée uniquement aux routes métier (`/materiels`, `/reservations`, `/demo-latency`) — **jamais** à `/health` ni `/metrics`.

Le déploiement dans `reservations-recette` (sans `Deployment` concurrent) repose sur :

- **Services** : `reservations-stable`, `reservations-canary` et `reservations-metrics` (ClusterIP headless pour le scraping individuel de chaque pod).
- **NGINX Ingress** : `reservations-ingress` (`Host: reservations.recette.local`) vers `reservations-stable`, complété automatiquement par `reservations-reservations-ingress-canary` géré par Argo Rollouts (`nginx.ingress.kubernetes.io/canary: "true"`).
- **Progression du Rollout** (`k8s/chantier-05/base/rollout.yaml`) : `setWeight: 10` → analyse Prometheus (`2m`) → `setWeight: 50` → `pause: 10s` → `setWeight: 100`.
- **Registre OCI local (`localhost:5000`)** — vrais digests immuables vérifiés dans `chantier-05/digests.env` :
  - `v2` (stable) : `sha256:88c73515f9749f8aa64dcdb4668c9a20c3190e30e0dd2b35d66a3267cacad64b`
  - `v3-healthy` : `sha256:82b4c761829aa346a5105db430e2c1c94f13c9a281dd50f4d7491e4d39994e80`
  - `v3-degraded` : `sha256:ac5d385f311d8371fb12ca676df716c3406a3d1a9465fc576b1c732b44656470`

### 7.2 Requêtes PromQL, seuils et gestion des données insuffisantes

Le `ServiceMonitor` (`release: monitoring`, intervalle `10 s`, timeout `5 s`) propage le label `rollouts-pod-template-hash` via `podTargetLabels`. L'`AnalysisTemplate` `reservations-canary-latency` évalue exclusivement le ReplicaSet candidat (`{{args.pod-hash}}`) sur les routes métier `route=~"/materiels|/reservations"` après un délai initial de `2m` :

- **`candidate-min-requests`** : `sum(increase(code212_http_requests_total{...}[2m]))` — `successCondition: len(result) > 0 && result[0] >= 20`, `failureCondition: "false"`, `inconclusiveLimit: 0`.
- **`candidate-avg-latency-seconds`** : ratio `sum(increase(..._sum[2m])) / sum(increase(..._count[2m]))` gardé par `and (sum(increase(code212_http_requests_total{...}[2m])) >= 20)`. Seuil configuré : **500 ms (`0,5 s`)**, `failureLimit: 0`, `inconclusiveLimit: 0`.

Ainsi, moins de `20` requêtes sur le candidat renvoie un vecteur vide et classe la mesure en **`Inconclusive`** (ni fausse promotion, ni faux échec de latence).

### 7.3 Résultats expérimentaux réels (Scénarios A et B)

![Mesures réelles Chantier 05 — latence et répartition client](diagrams/chantier-05-latency.svg)
*Figure 2 — Latences moyennes Prometheus comparées au seuil de 500 ms et répartition du trafic client dans les scénarios A et B (données issues des `AnalysisRun` réels du cluster Minikube).*

| Indicateur | Scénario A : V2 → V3 sain | Scénario B : V2 → V3 dégradé |
| :--- | :--- | :--- |
| `AnalysisRun` | `reservations-7b9ccfcdc8-2-1` | `reservations-6b67dfbc5-4-1` |
| Fenêtre d'analyse (UTC) | `23:12:08Z` → `23:14:08Z` | `23:15:19Z` → `23:17:19Z` |
| Trafic client envoyé | `400` req en `109,7 s` (`0` erreur HTTP) | `450` req en `109,8 s` (`0` erreur HTTP) |
| Répartition client observée | V2 : `321` (`12,2 ms`) / V3 : `79` (`12,9 ms`) *(inclut passage à 50 %)* | V2 : `411` (`91,3 %`, `13,5 ms`, p95 `20,7`) / V3 : `39` (`8,7 %`, `1 515,6 ms`, p95 `1 528,3`) |
| `candidate-min-requests` | `22,27` (≥ `20`) — **`Successful`** | `37,30` (≥ `20`) — **`Successful`** |
| `candidate-avg-latency-seconds` | `0,00109 s` ≈ **`1,09 ms`** (≤ `500 ms`) — **`Successful`** | `1,50222 s` ≈ **`1 502 ms`** (> `500 ms`) — **`Failed`** |
| Comparaison Prometheus (V2 vs candidat) | Candidat sain `1,09 ms` | V2 `74d5c4f75d` : `411` req, `0,96 ms` / V3 `6b67dfbc5` : `39` req, `1 502,31 ms` |
| Décision du `Rollout` | Passage `10 % → 50 %` *(reset manuel V2 avant fin `100 %` dans les événements capturés)* | **`RolloutAborted` (`Degraded`)**, poids canary ramené à **`0`**, ReplicaSet réduit à `0` |
| Préservation de V2 | Non applicable (promotion en cours) | `10/10` requêtes post-abort : HTTP `200` sur `v2` (`4,8 – 19,3 ms`) |

*Précision factuelle importante :* la documentation `docs/chantier-05-progressive-delivery.md` rapporte que le scénario A a progressé jusqu'à `100 %`, tandis que le snapshot JSON capturé ultérieurement (`k8s_reservations_recette_raw.json`) conserve l'étape `RolloutStepCompleted (setWeight: 50)` et l'`AnalysisRun` réussi à `23:14:08Z`, mais aucun événement `RolloutCompleted` pour la révision 2 avant le reset vers V2 à `23:15:09Z`. Pour cette raison, le chantier 06 classe `rollout-rev-2-7b9ccfcdc8` en `VERIFIED` et non en `READY`.

**Sources des résultats.** Les mesures et décisions du tableau proviennent des `AnalysisRun` et événements du snapshot Kubernetes réel référencé en Annexe D ; la figure est construite à partir de ces données. Aucune capture de l'interface Prometheus n'est utilisée. Les valeurs rapportées décrivent les analyses et réponses consignées dans le snapshot, sans prétendre fournir une capture de l'interface graphique.

---

## 8. Chantier 06 – Mesure des performances de livraison

### 8.1 Schéma d'événements, validation CSV et tests unitaires

Le répertoire `chantier-06/` implémente une chaîne autonome (Python `3.12.3`, **bibliothèque standard uniquement**, sans dépendance Kubernetes) composée de :

- `schemas/delivery-events.schema.json` : schéma canonique (`projectId`, `revision`, `commitSha`, `commitTimestamp`, `buildNumber`, `buildTimestamp`, `deploymentTimestamp`, `readyTimestamp`, `deploymentStatus`, plus `imageDigest`, `dataSource`, `notes`).
- `scripts/delivery_events.py` et `validate_csv.py` : normalisation stricte des fuseaux horaires en **UTC** (rejet des dates naïves sans offset), détection automatique du format large ou flux d'événements, déduplication idempotente, rejet des conflits de `commitSha` et des inversions chronologiques (`build < commit`, `ready < deploy`, etc.).
- `scripts/export_events.py` : adaptateurs en lecture seule pour Git (`git log`), API JSON Jenkins (`jenkins-json`) et snapshots Kubernetes (`k8s-snapshot`).
- `scripts/calculate_metrics.py` : calcul du *Lead Time* `commit → READY` (hors échecs) et de la fréquence de déploiement sur une fenêtre UTC explicite.
- `scripts/benchmark_maven.py` et `compare_runs.py` : harnais de benchmark Maven local avec vérification automatique de parité des sorties (`testsRun`, `jarGenerated`, `sbomGenerated`).

**Validation logicielle exécutée en direct lors de l'audit :** `python3 -m unittest discover -s chantier-06/tests -v` → **`12/12` tests réussis en `0,017 s`**.

### 8.2 Métriques réelles de livraison (données `actual_git` et `actual_kubernetes`)

Les exports réels sont stockés dans `chantier-06/data/actual/` : `git_commits_events.csv` (`8` commits réels, `cf52db0` → `9a6eb15`) et `k8s_recette_events.csv` (extrait de `k8s_reservations_recette_raw.json`, **sans aucun `commitSha` ni `buildNumber` fabriqué**).

![Chronologie réelle Kubernetes recette](diagrams/chantier-06-k8s-timeline.svg)
*Figure 3 — Chronologie réelle des 5 révisions observées dans `reservations-recette` (30 déc. 2026, UTC), issue de `k8s_reservations_recette_raw.json`.*

| Révision | Digest image | Début (UTC) | `READY` (UTC) | Statut | Lien Commit / Build | Compté fréq. (24 h) |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `deploy-placeholder-576f476946` | *(aucun)* | `22:58:18Z` | *(aucun)* | `DEPLOY_FAILED` | Absent | Exclu |
| `rollout-rev-1-74d5c4f75d` | `sha256:88c73515…` | `23:10:37Z` | `23:10:43Z` | `READY` | Absent | **Oui (#1)** |
| `rollout-rev-2-7b9ccfcdc8` | `sha256:82b4c761…` | `23:12:01Z` | *(aucun conservé)* | `VERIFIED` | Absent | Exclu |
| `rollout-rev-3-74d5c4f75d` | `sha256:88c73515…` | `23:15:09Z` | `23:15:11Z` | `READY` (reset V2) | Absent | **Oui (#2)** |
| `rollout-rev-4-6b67dfbc5` | `sha256:ac5d385f…` | `23:15:11Z` | *(aucun)* | `DEPLOY_FAILED` | Absent | Exclu |

- **Lead time `commit → READY` (DORA) :** **Non calculable (`count = 0`)** à partir des données Kubernetes live, car aucun objet Kubernetes ne porte d'annotation vérifiée `commitSha` ou `buildNumber` et Jenkins n'est pas disponible localement.
- **Fréquence de déploiement (fenêtre `2026-12-30T00:00:00Z` → `2026-12-31T00:00:00Z`, 24 h) :** **`2` événements `READY`** (soit `2,0 / jour`, extrapolé `14,0 / semaine`). *Distinction indispensable :* ces `2` événements correspondent à la **même version V2** (`sha256:88c73515…`, déploiement initial + reset avant le test dégradé), soit **1 seule version distincte** à l'état `READY` au cours d'une session de TP (et non une cadence de production).

### 8.3 Validation logicielle sur fixture synthétique (≠ CSV du professeur)

Le **CSV original fourni par l'enseignant n'est pas disponible** dans le dépôt. Pour tester les scripts de calcul sans jamais le simuler ni le remplacer, le projet inclut une fixture explicitement marquée `dataSource=synthetic_fixture` (`chantier-06/data/fixtures/synthetic_validation_example.csv`).

Résultats calculés dynamiquement (`synthetic_fixture_metrics.json`) :

- **V1 (`BUILD_FAILED`) :** exclu (`build_not_passed:BUILD_FAILED`, `missing_readyTimestamp`) ;
- **V2 (`READY`) :** `2026-12-15T09:20:00+01:00` → `09:33:00+01:00`, normalisé en `08:20:00Z` → `08:33:00Z` = **`780 s` (`13,0 min`)** ;
- **V3 (`DEPLOY_FAILED`) :** exclu (`deployment_failed`, `missing_readyTimestamp`) ;
- **Fréquence synthétique (24 h) :** `1` déploiement réussi (`1,0 / jour`).

*Avertissement :* ces chiffres valident uniquement le bon fonctionnement du code Python ; ils **ne constituent pas** des métriques réelles de livraison ni le jeu de données du professeur.

### 8.4 Benchmarks locaux Maven (≠ Lead Time DORA)

Les mesures ci-dessous portent **exclusivement sur le temps local de `mvn clean verify`** (OpenJDK `21.0.13.1`, Maven `3.8.7`, commit `9a6eb15`, cache `~/.m2` chaud, Testcontainers PostgreSQL `16-alpine`, `n = 3` paires entrelacées, `1` exécution d'échauffement de `21,960 s` exclue).

![Benchmarks locaux Maven — Chantier 06](diagrams/chantier-06-maven-benchmark.svg)
*Figure 4 — Comparaison du temps de build local Maven (`n = 3` paires, moustaches min/max). À gauche : comparaison équivalente avec génération SBOM active. À droite : essai hors ligne archivé et invalidé pour perte du SBOM.*

| Expérience | Variante et commande | État du cache | `n` | Min | Médiane | Moyenne | Max | Écart-type | SBOM | Parité |
| :--- | :--- | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| **A. Équivalente** | Baseline : `mvn -B -U clean verify` | Chaud, vérif. distante forcée | 3 | `21,640 s` | `22,740 s` | **`22,637 s`** | `23,531 s` | `0,950 s` | Oui | **Oui** |
| **A. Équivalente** | Métad. en cache : `mvn -B clean verify` | Chaud, métadonnées en cache | 3 | `22,195 s` | `23,523 s` | **`23,602 s`** | `25,087 s` | `1,448 s` | Oui | **Oui** |
| **B. Archivée** | Baseline : `mvn -B -U clean verify` | Chaud, vérif. distante forcée | 3 | `21,477 s` | `21,564 s` | `21,843 s` | `22,487 s` | `0,560 s` | Oui | **Non** |
| **B. Archivée** | Offline : `mvn -B -o -T 1C clean verify` | Chaud, hors ligne parallèle | 3 | `17,450 s` | `18,612 s` | `18,406 s` | `19,156 s` | `0,871 s` | **NON** | **Non** |

- **Résultat équivalent (Expérience A) :** écart moyen de **`+0,965 s` (`+4,26 %`)**, **`improvementSupportedByMeasurements = false`**. Sur ce projet mono-module avec cache chaud, la suppression de `-U` n'apporte aucune amélioration démontrée : le démarrage de PostgreSQL via Testcontainers et la variabilité JVM/Docker dominent le temps d'exécution.
- **Rejet du benchmark hors ligne (Expérience B) :** bien que `-o -T 1C` réduise la durée moyenne de `3,437 s` (`-15,74 %`), Maven journalise que `makeBom` exige le mode en ligne et l'ignore (`sbomGenerated=False`). `compare_runs.py` bloque automatiquement la conclusion (`outputsEquivalent=false`) car renoncer au SBOM viole le chantier 03.

### 8.5 Synthèse des limites de données du Chantier 06

1. Absence du CSV original du professeur ;
2. Absence d'exports Jenkins et de `target/provenance.json` ;
3. Absence d'historique de synchronisation Argo CD (`items: []`) ;
4. Rupture de traçabilité entre commits Git et objets Kubernetes (pas d'annotations `commitSha`/`buildNumber`) ;
5. Taille d'échantillon réduite (`n = 3` paires locales) non généralisable à un runner CI ou un cache froid.

**Artefacts de vérification.** Les tests sont consignés dans `chantier-06/tests/` et les sorties structurées sont conservées dans `chantier-06/reports/` et `chantier-06/data/actual/`. Le CSV enseignant n'étant pas disponible, la fixture synthétique n'est utilisée que pour valider le calculateur ; ses résultats ne sont pas présentés comme des données du cours.

---

## 9. Flux de bout en bout : V1, V2 et V3

Le schéma ci-dessous met en regard le cycle cible de bout en bout et l'état réel des preuves recueillies dans `reservations-code212`.

![Flux de bout en bout V1 -> V2 -> V3](diagrams/workflow-v1-v2-v3.svg)
*Figure 5 — Synthèse chronologique du flux V1 → V2 → V3 → Product Label et niveau de validation effectif de chaque étape.*

| Étape du flux attendu | Comportement / Statut cible | État de preuve actuel | Justification factuelle |
| :--- | :--- | :--- | :--- |
| **1. Soumission V1** (SHA Git, build en échec) | `TO_FIX` | **Configuré / local** | Logique persistée (`JdbcSubmissionRepository`), profil `-Ppact-missing-commit` et procédure SQL documentée ; pas de build Jenkins V1 archivé. |
| **2. Soumission V2** (SHA corrigé, tests + Pact OK) | `VERIFIED` | **Démontré localement** | `mvn -B clean verify` vert (`16/16`), contrat Pact vérifié, `target/bom.json` généré (9 composants) ; pas de build Jenkins V2 archivé. |
| **3. Approbation image V2 et digest** | `APPROVED` (digest lié au SHA) | **Simulé / partiel** | `Jenkinsfile` crée `target/provenance.json` avec `docker-image-id` local (absent localement) et simule le refus. En chantier 05, un vrai digest OCI `v2` (`sha256:88c73515…`) a été poussé vers `localhost:5000`. |
| **4. Déploiement recette V2 et santé** | `READY` (`/health` 200 OK) | **Démontré sur cluster (hors Argo CD)** | `rollout-rev-1-74d5c4f75d` et `rollout-rev-3-74d5c4f75d` ont atteint `READY` avec l'image `v2@sha256:88c73515…`. En revanche, aucune `Application` Argo CD n'a été synchronisée (`items: []`). |
| **5. Scénario de dégradation V3** | `DEPLOY_FAILED` | **Démontré avec outils réels** | `rollout-rev-4-6b67dfbc5` (`v3-degraded`, `1 502 ms` > `500 ms`) a été automatiquement avorté par Argo Rollouts (`canary-weight: 0`), préservant V2 (`10/10` HTTP `200`). |
| **6. Attribution du Product Label à V2** | Label V2 lié à `commitSha` + `digest` | **Non vérifié de bout en bout** | Aucune annotation `commitSha`/`buildNumber` n'existe sur les pods/Rollouts Kubernetes, aucun build Jenkins n'est relié au digest OCI et aucun mécanisme d'attribution automatique du *Product Label* n'est démontré. |

**Conclusion sur le flux E2E :** on ne peut **pas** affirmer que la chaîne continue automatisée `Git → Jenkins → OCI → Argo CD → Product Label` a été exécutée de bout en bout dans cet environnement. En revanche, les briques techniques majeures (persistance PostgreSQL/Flyway, contrat Pact, SBOM CycloneDX, Progressive Delivery avec rejet automatique et instrumentation métrique Chantier 06) sont implémentées et testées dans leurs périmètres respectifs.

---

## 10. Conclusion

### 10.1 Ce qui a été implémenté et démontré

- **Chantier 01 :** schéma PostgreSQL `submissions` avec 5 contraintes d'intégrité, migration Flyway `V1`, dépôt JDBC transactionnel idempotent (`FOR UPDATE`) et `6/6` tests Testcontainers verts (ainsi que `8/8` tests métier `ServiceReservationsTest`).
- **Chantier 02 :** contrat Pact v3 généré par `BuildResultConsumerPactTest`, vérifié par `BuildResultProviderIT` (`16/16` tests Maven verts au total), et mécanisme de blocage `-Ppact-missing-commit` prêt pour Jenkins.
- **Chantier 03 :** conteneurisation `eclipse-temurin:17-jre`, génération automatique du SBOM CycloneDX (`9` composants compile/runtime), et script `Jenkinsfile` liant SHA, build, `docker-image-id` local et SHA-256 du SBOM avec simulation de refus.
- **Chantier 04 :** structure Kustomize `base` + `overlays/recette` (sondes `/health`, `securityContext`, ressources), deux manifestes Argo CD (`recette-application.yaml` et `recette-chantier-05-application.yaml`) et procédure de rollback auditable via `git revert`.
- **Chantier 05 :** démonstration réelle sur Minikube avec Argo Rollouts `v1.11.0`, NGINX Ingress `v1.15.1`, Prometheus `v3.17.0` et registre OCI `localhost:5000` ; rejet automatique du candidat dégradé (`1 502 ms` vs seuil `500 ms`, `37,30` req ≥ `20`) et maintien intégral de V2 (`10/10` HTTP `200`).
- **Chantier 06 :** schéma canonique UTC, validateur/exportateurs/calculateur DORA (`12/12` tests unitaires), export réel Git (8 commits) et Kubernetes (5 révisions, `2` événements `READY` en 24 h), validation synthétique distincte (`V2 = 13 min`), et benchmark Maven équivalent documentant honnêtement l'absence de gain (`+4,26 %`) ainsi que le rejet du mode hors ligne sans SBOM.

### 10.2 Contribution des six chantiers et limites restantes

Ensemble, les chantiers forment une architecture de contrôle par barrières successives (données → contrat → artefact → déploiement GitOps → trafic réel → mesure). Les principales limites restantes sont :

1. Absence d'instance Jenkins active (et donc de journaux/builds archivés et de `target/provenance.json`) ;
2. Absence de push vers un registre OCI distant dans le `Jenkinsfile` (seul `docker-image-id` local est attesté en chantier 03, sans signature cryptographique Cosign/SLSA) ;
3. Absence de synchronisation réelle Argo CD (`argocd_applications_raw.json`: `items: []`) ;
4. Rupture de traçabilité `commitSha` / `buildNumber` sur les ressources Kubernetes empêchant le calcul réel du *lead time* DORA ;
5. Absence du CSV original du professeur et de l'énoncé PDF dans le workspace ;
6. Exécution du conteneur en utilisateur `root` (absence d'instruction `USER` dans le `Dockerfile`) et échantillon de benchmark Maven limité (`n = 3` en cache chaud).

### 10.3 Perspectives d'amélioration

- Exécuter la chaîne complète sur un serveur Jenkins relié au registre OCI (`localhost:5000` ou GHCR), avec publication du vrai digest `@sha256:` et signature Cosign/SLSA ;
- Injecter les annotations `code212.uca.ma/commit-sha` et `code212.uca.ma/build-number` dans les manifestes Kustomize/Rollout (et prévoir une migration Flyway `V2__create_delivery_events.sql` pour stocker les horodatages `TIMESTAMPTZ`) afin de rendre le *lead time* DORA calculable automatiquement ;
- Appliquer et synchroniser réellement l'`Application` Argo CD dans le cluster recette et archiver les captures de rollback via `git revert` ;
- Ajouter un utilisateur non-root dans les `Dockerfile`s afin d'activer `runAsNonRoot: true` ;
- Valider le CSV original du professeur lorsqu'il sera disponible et archiver les sorties des outils si les intégrations Jenkins ou Argo CD sont exécutées.

---

## Annexes

### Annexe A — Commandes de reproduction principales

```sh
# Chantiers 01, 02 et 03 : compilation, tests PostgreSQL/Testcontainers, Pact et SBOM
mvn -B clean verify

# Chantier 02 : simulation du fournisseur Pact incompatible (doit échouer)
mvn -B -Ppact-missing-commit clean verify

# Chantier 04 : rendu Kustomize local et application Argo CD
kubectl kustomize k8s/overlays/recette
kubectl apply -f argocd/recette-application.yaml
argocd app get reservations-recette

# Chantier 05 : vérification des scénarios de progressive delivery
kubectl apply -k k8s/chantier-05/overlays/recette
./chantier-05/scripts/run-traffic.sh http://127.0.0.1:18080 reservations.recette.local 450 110
./chantier-05/scripts/verify-scenario.sh

# Chantier 06 : tests unitaires Python (stdlib), métriques K8s réelles et benchmarks Maven
python3 -m unittest discover -s chantier-06/tests -v
python3 chantier-06/scripts/validate_csv.py chantier-06/data/fixtures/synthetic_validation_example.csv --strict
python3 chantier-06/scripts/calculate_metrics.py chantier-06/data/actual/k8s_recette_events.csv \
  --start 2026-12-30T00:00:00Z --end 2026-12-31T00:00:00Z
python3 chantier-06/scripts/benchmark_maven.py --repo . --pairs 3 \
  --output-csv chantier-06/data/actual/maven_benchmark_runs.csv \
  --output-meta chantier-06/data/actual/maven_benchmark_meta.json
python3 chantier-06/scripts/compare_runs.py chantier-06/data/actual/maven_benchmark_runs.csv \
  --meta chantier-06/data/actual/maven_benchmark_meta.json
```

### Annexe B — Résultats synthétiques des suites de tests vérifiées

| Suite de tests | Outil | Tests exécutés | Échecs / Erreurs | Durée observée | Statut |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `ServiceReservationsTest` | Surefire (`target/`) | 8 | 0 / 0 | `0,190 s` | Réussi |
| `JdbcSubmissionRepositoryTest` | Surefire + Testcontainers | 6 | 0 / 0 | `8,470 s` | Réussi |
| `BuildResultConsumerPactTest` | Surefire + Pact Consumer | 1 | 0 / 0 | `1,461 s` | Réussi |
| `BuildResultProviderIT` | Failsafe + Pact Provider | 1 | 0 / 0 | `1,941 s` | Réussi |
| **Total Java (Maven)** | `mvn -B clean verify` | **16** | **0 / 0** | **`12,062 s`** *(snapshot initial : `38,539 s`)* | **Réussi** |
| `test_delivery_metrics.py` | Python `unittest` | 12 | 0 / 0 | `0,017 s` | Réussi |

### Annexe C — Arborescence pertinente du dépôt

```text
reservations-code212/
├── pom.xml, Dockerfile, .dockerignore, Jenkinsfile, README.md
├── src/main/java/ma/uca/code212/
│   ├── Application.java, Reservation.java, ServiceReservations.java
│   ├── submissions/   # Submission, SubmissionStatus, SubmissionDatabase, JdbcSubmissionRepository
│   └── buildresult/   # BuildResult, BuildResultClient
├── src/main/resources/db/migration/V1__create_submissions.sql
├── src/test/java/ma/uca/code212/
│   ├── ServiceReservationsTest.java
│   ├── submissions/JdbcSubmissionRepositoryTest.java
│   └── buildresult/   # BuildResultConsumerPactTest, BuildResultProviderIT, BuildResultProviderServer
├── k8s/base/, k8s/overlays/recette/, argocd/recette-application.yaml
├── k8s/chantier-05/{base,overlays/recette}/, argocd/recette-chantier-05-application.yaml
├── chantier-05/{app/, scripts/, digests.env}
├── chantier-06/{schemas/, scripts/, data/actual/, data/fixtures/, reports/, tests/}
├── docs/
│   ├── chantier-04-gitops.md, chantier-05-progressive-delivery.md, chantier-06-delivery-metrics.md
│   ├── diagrams/      # 5 graphiques/schémas SVG générés depuis les données réelles
│   ├── evidence-checklist.md
│   ├── rapport-final-code212.md
│   └── rapport-final-code212.pdf
└── target/            # JAR, bom.json, pacts/, surefire-reports/, failsafe-reports/ (provenance.json absent)
```

### Annexe D — Références aux preuves et artefacts clés

- **Contrat Pact généré :** `target/pacts/submission-service-build-result-provider.json` (SHA-256 `79a9b478c633249f450ea72d7fad650fe1ec592e35e1ac98c23b18a7618ff7fb`)
- **SBOM CycloneDX :** `target/bom.json` (9 composants compile/runtime ; pré-benchmark `bffcb6f7…` / actuel `832030ea…`)
- **Digests OCI Chantier 05 :** `chantier-05/digests.env`
- **Snapshots cluster :** `chantier-06/data/actual/k8s_reservations_recette_raw.json`, `argocd_applications_raw.json`, `kubectl_version.json`
- **Exports & rapports Chantier 06 :** `git_commits_events.csv`, `k8s_recette_events.csv`, `k8s_recette_metrics_24h.json`, `synthetic_fixture_metrics.json`, `maven_benchmark_comparison.json`, `maven_benchmark_offline_sbom_skipped_comparison.json`, `maven_initial_build_metadata.json`
- **Historique Git récent :** `cf52db0` (initial) → `d2661b4` (Ch. 01) → `fcda858` (Ch. 02) → `1a1a337` (Ch. 03) → `bc22c14` (PR #1 Ch. 04) → `9a6eb15` (PR #2 Ch. 05) → `f753344` (PR #3 Ch. 06)
