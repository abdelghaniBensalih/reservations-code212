# Chantier 04 — Déploiement GitOps et rollback (environnement `recette`)

Ce document décrit l'architecture Kubernetes/Kustomize, la synchronisation Argo CD, la procédure de rollback GitOps par digest immuable et les commandes de vérification pour le service Java 17 `reservations`.

> Aucun fichier des chantiers 01, 02 et 03 (`src/`, `pom.xml`, `Dockerfile`, `.dockerignore`, `Jenkinsfile`, `README.md`) n'est modifié.

## 1. Caractéristiques applicatives vérifiées

- Serveur HTTP JDK pur (`com.sun.net.httpserver.HttpServer`), classe principale `ma.uca.code212.Application` (pas de Spring Boot).
- Port : argument CLI `8080` (`ENTRYPOINT ["java", "-jar", "/app/reservations.jar", "8080"]`).
- Adresse d'écoute : variable d'environnement `SERVER_ADDRESS` (`127.0.0.1` par défaut en Java, `0.0.0.0` dans le `Dockerfile` et explicitement définie dans le `Deployment`).
- État : service métier `ServiceReservations` en mémoire. Aucune base PostgreSQL n'est requise au runtime.
- Routes HTTP :
  - `GET /health` → `200 OK`, corps `ok\n` (utilisé pour `readinessProbe` et `livenessProbe`).
  - `GET /materiels` → `200 OK`.
  - `GET /reservations` → `200 OK`.

## 2. Architecture et arborescence

```text
k8s/
  base/
    kustomization.yaml      # Ressources communes
    deployment.yaml         # Deployment, probes /health:8080, ressources, securityContext
    service.yaml            # Service ClusterIP port 8080 -> targetPort http
  overlays/
    recette/
      kustomization.yaml    # Namespace, label env=recette, replicas, digest OCI immuable
      namespace.yaml        # Namespace reservations-recette
argocd/
  recette-application.yaml  # Argo CD Application suivant k8s/overlays/recette
docs/
  chantier-04-gitops.md     # Documentation (ce fichier)
```

### Choix de sécurité et de configuration

- `allowPrivilegeEscalation: false` et `capabilities.drop: ["ALL"]` sont activés sur le conteneur.
- Le `Dockerfile` (Chantier 03) ne définit pas de directive `USER` : l'image `eclipse-temurin:17-jre` s'exécute donc en root par défaut. `runAsNonRoot: true` n'a pas été activé sans `runAsUser` afin d'éviter un `CreateContainerConfigError`.
- Aucune donnée secrète ni identifiant n'est stocké dans Git. Si le dépôt GitHub devient privé ou si le registre OCI exige une authentification, configurez les secrets directement dans Argo CD / Kubernetes (jamais dans le dépôt).

## 3. Référence d'image immuable (digest SHA-256)

Dans l'état actuel du dépôt, le `Jenkinsfile` (Chantier 03) construit uniquement une image locale `code212/reservations:<commit>` et enregistre un `docker-image-id` local dans `target/provenance.json`, et **non** un digest de manifeste OCI publié sur un registre.

Par conséquent, `k8s/overlays/recette/kustomization.yaml` utilise un **placeholder explicite** (aucun digest fictif) :

```yaml
images:
  - name: reservations-image
    newName: REPLACE_WITH_REGISTRY/code212/reservations
    digest: sha256:REPLACE_WITH_DIGEST_FROM_CHANTIER_03
```

Ce qui rend :

```text
REPLACE_WITH_REGISTRY/code212/reservations@sha256:REPLACE_WITH_DIGEST_FROM_CHANTIER_03
```

### Remplacer le placeholder par le vrai digest OCI

Une fois l'image poussée vers votre registre OCI (ex. GHCR, Docker Hub, ou registre local accessible depuis Minikube), récupérez le digest du manifeste :

```sh
docker push <REGISTRY>/<REPO>:<TAG>
docker buildx imagetools inspect <REGISTRY>/<REPO>:<TAG> --format '{{json .Manifest.Digest}}'
# ou :
docker inspect --format='{{index .RepoDigests 0}}' <REGISTRY>/<REPO>:<TAG>
```

Mettez ensuite à jour `newName` et `digest` dans `k8s/overlays/recette/kustomization.yaml` avec la valeur exacte retournée (format `sha256:<64 caractères hexadécimaux>`), puis commitez et poussez sur la branche suivie par Argo CD.

## 4. Synchronisation Argo CD

Le manifeste `argocd/recette-application.yaml` configure Argo CD pour :
- Dépôt : `https://github.com/abdelghaniBensalih/reservations-code212.git`
- Branche (`targetRevision`) : `main` (pour tester avant fusion, modifiez temporairement vers `feature/chantier-04-gitops`)
- Dossier (`path`) : `k8s/overlays/recette`
- Destination : cluster local `https://kubernetes.default.svc`, namespace `reservations-recette`
- Politique de sync : `automated` (`prune: true`, `selfHeal: true`) + `CreateNamespace=true`

## 5. Procédure de rollback GitOps reproductible

> N'utilisez **pas** `kubectl rollout undo` comme démonstration principale : dans une approche GitOps avec `selfHeal: true`, la source de vérité est Git et Argo CD rétablirait l'état déclaré dans le dépôt.

1. **Enregistrer le digest stable (V2)** avant le déploiement candidat :
   ```sh
   V2_DIGEST="sha256:<DIGEST_V2_REEL>"
   echo "${V2_DIGEST}" > /tmp/recette-v2.digest
   git rev-parse HEAD > /tmp/recette-v2.commit
   ```
   (Vérifiez que `k8s/overlays/recette/kustomization.yaml` référence bien `V2_DIGEST` et que le pod est `Ready`.)

2. **Promouvoir le digest candidat (V3/RC)** par commit Git :
   - Remplacez `digest:` dans `k8s/overlays/recette/kustomization.yaml` par `sha256:<DIGEST_CANDIDAT_REEL>`.
   - Commitez et poussez :
     ```sh
     git add k8s/overlays/recette/kustomization.yaml
     git commit -m "chore(recette): deploy candidate digest"
     git push origin main
     ```
   - Attendez la synchronisation Argo CD (ou forcez un rafraîchissement : `argocd app sync reservations-recette`).
   - Notez le SHA du commit candidat : `git rev-parse HEAD`.

3. **Vérifier le déploiement candidat** :
   - Contrôlez la révision Git dans Argo CD, l'image/imageID des pods et `GET /health` (commandes en section 6).

4. **Exécuter le rollback par Git** (recommandé : `git revert`, qui conserve un historique auditable) :
   ```sh
   git revert --no-edit HEAD
   git push origin main
   ```
   *(Variante équivalente : restaurer explicitement `digest: sha256:<DIGEST_V2_REEL>` dans `k8s/overlays/recette/kustomization.yaml`, puis `git commit` et `git push`.)*

5. **Laisser Argo CD synchroniser** :
   - Grâce à `syncPolicy.automated`, Argo CD détecte le nouveau commit et déploie automatiquement le digest V2.

6. **Vérifier l'état après rollback** :
   - Confirmez que la révision Git synchronisée correspond au commit de rollback.
   - Confirmez que le digest du conteneur en cours d'exécution est revenu à `V2_DIGEST`.
   - Confirmez que `GET /health` renvoie `ok`.

## 6. Commandes exactes de test et de vérification

### Rendu local (hors cluster)

```sh
kubectl kustomize k8s/overlays/recette
```

### Déploiement initial des manifestes

```sh
# Via Argo CD (recommandé pour GitOps)
kubectl apply -f argocd/recette-application.yaml

# Optionnel : application directe ponctuelle pour tester les manifestes sans Argo CD
kubectl apply -k k8s/overlays/recette
```

### Vérifier les pods, le Deployment et le Service

```sh
kubectl -n reservations-recette get deploy,rs,pods,svc -o wide
kubectl -n reservations-recette rollout status deployment/reservations
kubectl -n reservations-recette describe deployment/reservations
```

### Vérifier le digest d'image réellement déployé

```sh
# Image déclarée dans le Deployment
kubectl -n reservations-recette get deployment/reservations \
  -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'

# Image demandée et imageID réellement tirée sur le(s) pod(s)
kubectl -n reservations-recette get pods -l app.kubernetes.io/name=reservations \
  -o jsonpath='{range .items[*]}{.metadata.name}{"  image="}{.status.containerStatuses[0].image}{"  imageID="}{.status.containerStatuses[0].imageID}{"\n"}{end}'
```

### Vérifier la synchronisation Argo CD et la révision Git

```sh
# Via CLI argocd
argocd app get reservations-recette
argocd app wait reservations-recette --sync --health --timeout 120

# Via kubectl (CRD Application)
kubectl -n argocd get application reservations-recette \
  -o jsonpath='sync={.status.sync.status} health={.status.health.status} revision={.status.sync.revision}{"\n"}'
```

Comparer cette révision avec le commit Git attendu :

```sh
git rev-parse HEAD
```

### Appeler l'endpoint `/health`

```sh
kubectl -n reservations-recette port-forward svc/reservations 18080:8080 &
PF_PID=$!
sleep 2
curl -i http://127.0.0.1:18080/health
kill "$PF_PID"
```

Résultat attendu : HTTP `200 OK` et corps `ok`.

### Exécuter le rollback et vérifier l'image précédente

```sh
# Rollback via Git
git revert --no-edit HEAD
git push origin main

# Attendre la réconciliation Argo CD
argocd app sync reservations-recette --prune
argocd app wait reservations-recette --sync --health --timeout 120

# Vérifier la révision Git déployée
kubectl -n argocd get application reservations-recette \
  -o jsonpath='sync={.status.sync.status} health={.status.health.status} revision={.status.sync.revision}{"\n"}'

# Vérifier que le digest V2 tourne de nouveau
kubectl -n reservations-recette get pods -l app.kubernetes.io/name=reservations \
  -o jsonpath='{range .items[*]}{.metadata.name}{"  image="}{.status.containerStatuses[0].image}{"  imageID="}{.status.containerStatuses[0].imageID}{"\n"}{end}'

# Vérifier la santé du service après rollback
kubectl -n reservations-recette port-forward svc/reservations 18080:8080 &
PF_PID=$!
sleep 2
curl -fsS http://127.0.0.1:18080/health
kill "$PF_PID"
```
