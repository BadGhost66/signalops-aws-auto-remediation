# Déploiement de SignalOps sur AWS

## 1. Vue d'ensemble

Le déploiement de SignalOps consiste à créer et à relier les ressources
AWS nécessaires pour surveiller un service de démonstration, détecter
une dégradation et déclencher un traitement automatisé. Cette première
mise en place est réalisée **manuellement depuis la console AWS**.
Quelques commandes en terminal sont toutefois nécessaires pour
construire et publier l'image Docker de la fonction de diagnostic,
valider la définition Step Functions et effectuer certains tests.


La progression suit les dépendances de l'architecture : préparer les
ressources de données et de communication, déployer l'API et les
fonctions Lambda, configurer la surveillance, mettre en place
l'orchestration, relier les événements, puis valider le fonctionnement
de bout en bout.

Avant les créations, nous avons configurer un budget AWS et une alerte e-mail et evaluer 
la facturation de l'architecture avec aws pricing calculator 

## 3. Créer les ressources de base

La première phase prépare les ressources que les fonctions et le
workflow utiliseront ensuite.

  -----------------------------------------------------------------------
  Ressource                           Ce qui est créé et pourquoi
  ----------------------------------- -----------------------------------
  **DynamoDB --                       Une table avec `pk` comme clé de
  `SignalOpsDemoState`**              partition et une capacité
                                      On-demand. On y ajoute l'élément
                                      `SERVICE#demo-api` avec
                                      `mode=healthy`. La table conserve
                                      l'état du service et les
                                      métadonnées des incidents.

  **Amazon S3**                       Un bucket privé, avec blocage de
                                      l'accès public et chiffrement par
                                      défaut. Il accueillera les rapports
                                      d'incident JSON sous le préfixe
                                      `incidents/`.

  **Amazon SNS -- `SignalOpsAlerts`** Un topic Standard et une
                                      souscription e-mail. L'abonnement
                                      doit être confirmé ; SNS servira à
                                      transmettre les notifications à
                                      l'opérateur.

  **Amazon SQS**                      Une file principale
                                      `SignalOpsEventsQueue` et une DLQ
                                      `SignalOpsEventsDLQ`. La DLQ est
                                      associée à la file principale avec
                                      un maximum de trois réceptions afin
                                      d'isoler les messages qui échouent
                                      à répétition.

  **Amazon ECR --                     Un dépôt privé destiné à stocker
  `signalops-diagnostics`**           l'image Docker de la fonction de
                                      diagnostic. Le dépôt est créé
                                      maintenant ; l'image sera publiée
                                      ultérieurement.
  -----------------------------------------------------------------------

À ce stade, les ressources de stockage et de communication sont prêtes,
mais elles ne sont pas encore reliées aux fonctions qui les utiliseront.

## 4. Déployer l'API et mettre en place la surveillance

Il faut d'abord créer le rôle IAM de la mini-API. Il lui accorde les
droits nécessaires pour lire l'état du service dans DynamoDB et publier
une métrique personnalisée dans CloudWatch, ainsi que les permissions de
journalisation. La fonction Lambda `SignalOpsDemoApi` est ensuite créée
à partir de `app/mini_api/handler.py`. Son environnement doit notamment
contenir le nom de la table DynamoDB.

Après avoir testé la fonction directement, on crée une API HTTP dans API
Gateway avec une seule route publique : `GET /work`, intégrée à cette
Lambda. Lorsque DynamoDB indique `healthy`, l'API doit retourner HTTP
200. En cas d'état dégradé ou d'échec simulé, elle retourne HTTP 503 et
le code envoie la métrique `SignalOpsDemo/FailureCount`, avec la
dimension `Service=demo-api`.

CloudWatch est ensuite configuré pour surveiller cette métrique.
L'alarme `SignalOps-Demo-Errors` utilise la somme des erreurs sur une
période d'une minute et passe à l'état `ALARM` lorsque le total atteint
ou dépasse trois. Les données manquantes sont considérées comme non
alarmantes. Point important : CloudWatch ne compte pas directement les
requêtes HTTP ; **c'est le code de la mini-API qui publie explicitement
une métrique à chaque requête en échec**. CloudWatch agrège ensuite les
mesures et évalue le seuil.

Un contrôle en mode `degraded` permet de vérifier qu'une requête produit
une réponse 503 et une métrique. L'état est ensuite remis à `healthy`
pour éviter de déclencher le workflow avant que les composants de
traitement soient prêts.

## 5. Déployer les fonctions de traitement

Trois fonctions Lambda sont ensuite créées pour être appelées par le
workflow.

### Diagnostic : Docker, ECR et Lambda

La fonction `SignalOpsDiagnostics` est déployée à partir d'une **image
conteneur**, contrairement aux autres fonctions du projet. Depuis le
poste de travail, Docker construit cette image à partir du dossier
`app/diagnostic` et de son Dockerfile, en ciblant l'architecture
`linux/amd64`. Le poste est ensuite authentifié auprès d'ECR, puis
l'image est taguée et publiée dans le dépôt privé
`signalops-diagnostics`.

La fonction Lambda est créée en sélectionnant cette image ECR. Son rôle
IAM lui permet notamment de lire l'état du service dans DynamoDB. Il
faut bien distinguer les responsabilités : **Docker construit l'image,
ECR la stocke et Lambda exécute la fonction à partir de cette image**.
La fonction relit l'état du service et retourne un diagnostic structuré,
notamment un niveau de sévérité.

### Remédiation

La fonction `SignalOpsRemediate`, créée à partir de
`app/remediate/handler.py`, reçoit les informations nécessaires et peut
mettre à jour l'état du service dans DynamoDB. Son rôle IAM lui accorde
les droits de lecture et de mise à jour sur la table. La réparation est
conditionnelle : elle ne doit faire passer le service de `degraded` à
`healthy` que si son état est effectivement `degraded`. Un test direct
vérifie la première mise à jour, puis confirme qu'une seconde invocation
ne modifie pas inutilement l'état.

### Rapport

La fonction `SignalOpsReporter`, créée à partir de
`app/report/handler.py`, produit le rapport d'incident. Son rôle IAM lui
permet d'écrire les métadonnées dans DynamoDB et le fichier JSON dans le
bucket S3. Un test direct doit confirmer la présence de l'objet sous
`incidents/` et de l'élément d'incident correspondant dans DynamoDB.

Ces tests isolés servent à vérifier chaque fonction et ses accès avant
de les intégrer au processus complet.

## 6. Créer le workflow et connecter les événements

Une fois les fonctions disponibles, il faut créer le rôle IAM
d'exécution de Step Functions. Ce rôle autorise la machine d'états à
invoquer les trois fonctions Lambda --- diagnostic, remédiation et
rapport --- et à publier sur le topic SNS. Les autorisations doivent
cibler les ARN exacts.

La machine `SignalOpsIncidentWorkflow` est créée à partir de
`workflow/incident-workflow.template.json`. Ce fichier décrit les étapes
du traitement, mais contient des marqueurs qui doivent être remplacés
par les ARN réels des Lambdas et du topic SNS. La définition complétée
est enregistrée dans un fichier final puis validée avec AWS CLI avant sa
création dans Step Functions. Le type choisi est **Standard**, afin de
disposer notamment de l'historique des exécutions.

Le workflow coordonne le diagnostic, le choix de la branche selon la
sévérité, la remédiation éventuelle, l'enregistrement de la décision, la
génération du rapport et la notification. Il définit également les
tentatives de reprise et le traitement des erreurs. La Lambda de rapport
archive le JSON dans S3 et écrit les métadonnées dans DynamoDB ; **la
publication de la notification SNS est effectuée directement par Step
Functions**.

Ensuite, la Lambda `SignalOpsDispatcher` est créée à partir de
`app/dispatcher/handler.py`. Son rôle IAM lui permet de consommer les
messages SQS et de démarrer une exécution de la machine Step Functions
grâce à `states:StartExecution`. La variable d'environnement
`STATE_MACHINE_ARN` doit contenir l'ARN exact de la machine, et
`ALARM_NAME` le nom de l'alarme attendue. On ajoute enfin un déclencheur
SQS à cette Lambda, avec une taille de lot de un.

Il reste à créer la règle EventBridge `SignalOps-Alarm-To-SQS`. Son
filtre ne retient que les événements de changement d'état d'alarme
CloudWatch correspondant à `SignalOps-Demo-Errors` lorsque l'état
devient `ALARM`. La cible de la règle est la file
`SignalOpsEventsQueue`. La politique d'accès de cette file doit
autoriser le service EventBridge à envoyer des messages, en limitant
cette autorisation à l'ARN de la règle concernée.

Le chemin entre les services doit être bien compris : **CloudWatch
signale le changement d'état ; EventBridge filtre l'événement et
l'envoie à SQS ; le déclencheur de source d'événements Lambda permet au
dispatcher de consommer le message ; le dispatcher démarre enfin Step
Functions.** Le dispatcher n'est donc pas directement déclenché par SNS
ni par EventBridge.

## 7. Effectuer le test de bout en bout

Lorsque toutes les ressources sont créées et reliées, le test principal
permet de vérifier le parcours complet.

On commence avec `SERVICE#demo-api` en mode `healthy` et l'alarme à
l'état `OK`. On change ensuite le mode en `degraded`, puis on envoie
rapidement plusieurs requêtes `GET /work`. L'API doit répondre HTTP 503
et publier les métriques d'échec. Lorsque le seuil est atteint,
CloudWatch passe à l'état `ALARM`.

EventBridge transmet alors l'événement à SQS. Le dispatcher consomme le
message et démarre une exécution Step Functions. Le workflow appelle la
fonction de diagnostic, choisit la branche correspondant à la sévérité
et, dans le scénario `degraded`, appelle la fonction de remédiation.
Celle-ci remet l'état du service à `healthy`. Le workflow fait ensuite
générer le rapport, puis publie la notification SNS.

Pour considérer ce scénario comme vérifié, il faut contrôler plusieurs
résultats : DynamoDB indique de nouveau `healthy`, une nouvelle requête
API retourne HTTP 200, un élément d'incident existe dans DynamoDB, un
rapport JSON est présent dans S3 et l'e-mail SNS est reçu. Le simple
fait de recevoir un e-mail ne suffit donc pas à prouver que la
remédiation a fonctionné.

Les autres scénarios, notamment le cas `critical` sont egalement testés et consignés.
