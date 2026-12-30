# Réservation de matériel · Code 212

Service Java 17 pour un catalogue de matériel et la réservation de créneaux. Le domaine gère les réservations, les conflits horaires et les annulations en mémoire. Le serveur HTTP de démonstration expose trois routes GET et écoute uniquement sur la machine locale. Les opérations métier de création et d’annulation sont couvertes par les tests et restent dans le service Java.

## Démarrage local

Avec un JDK 17+, Maven 3.9+ et accès à Maven Central ou au miroir de l’établissement pour le premier build :

```sh
mvn -B clean verify
java -jar target/reservations-1.0.0.jar 8080
```

Depuis un second terminal :

```sh
curl -fsS http://127.0.0.1:8080/health
curl -fsS http://127.0.0.1:8080/materiels
curl -fsS http://127.0.0.1:8080/reservations
```

La première commande renvoie `ok`. Le catalogue contient trois matériels et une réservation de démonstration apparaît dans la liste. Arrêtez le serveur avec Ctrl+C.

## Jenkins

Versionnez le contenu de cette archive à la racine d’un dépôt Git. Utilisez un agent Linux disposant de Git, du JDK 17+ et de Maven dans le PATH. Si plusieurs agents ont des configurations différentes, remplacez `agent any` par un bloc `agent { label 'LABEL_DU_LABO' }`. Créez un job Pipeline avec **Pipeline script from SCM**, sélectionnez Git et indiquez `Jenkinsfile` comme chemin du script. Le pipeline initial récupère les sources et lance Maven. Les TP indiquent les étapes à ajouter au fil des séances.

## Soumissions et PostgreSQL

Le dépôt `JdbcSubmissionRepository` conserve chaque soumission sous la clé unique projet/révision. Chaque enregistrement contient le SHA Git, le statut, le numéro de build et, lorsqu'il est disponible, le digest de l'image. Un résultat de build est refusé si son SHA diffère de celui de la soumission. Répéter exactement le même résultat pour le même build est idempotent.

Flyway applique les migrations depuis `src/main/resources/db/migration`. Les tests du dépôt démarrent un PostgreSQL éphémère avec Testcontainers ; l'agent Jenkins doit donc avoir accès à Docker. `mvn -B clean verify` lance ces tests avec Surefire, et Jenkins publie leurs rapports XML même si la vérification échoue.

Pour démontrer le blocage CI demandé, introduisez temporairement une erreur SQL dans la migration, lancez le job et vérifiez son échec dans l'étape « Tests et migration PostgreSQL ». Rétablissez ensuite la migration et relancez le même job : les tests doivent passer avant qu'une étape de livraison puisse être exécutée.

## Contrat du résultat de build

`BuildResultClient` consomme `GET /build-result?commit=<sha>&buildNumber=<n>`, dont la réponse contient `commit`, `buildNumber` et `passed`. Le test consommateur génère le contrat dans `target/pacts`; `BuildResultProviderIT` démarre un fournisseur HTTP local et Failsafe vérifie ce contrat pendant `mvn -B clean verify`.

Dans Jenkins, laissez `SIMULATE_MISSING_COMMIT` décoché pour le cas vert. Cochez-le pour omettre volontairement `commit` du fournisseur : la vérification Pact échoue, le job devient rouge et l'étape de promotion simulée n'est pas exécutée. Décochez-le et relancez le job pour rétablir le fournisseur conforme. Le test métier `rejectsBuildResultForAnotherCommit` reste distinct et vérifie le refus d'un SHA différent de celui de la soumission.
