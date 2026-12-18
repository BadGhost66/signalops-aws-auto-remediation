# Architecture technique

## 1. Architecture generale

SignalOps repose sur deux chemins :

- **Chemin synchrone :** un client appelle une API qui retourne immédiatement 200 ou 503.
- **Chemin asynchrone :** le signal de supervision déclenche une chaîne qui peut diagnostiquer, réessayer, écrire des traces et notifier sans immobiliser la requête HTTP initiale.


```mermaid
flowchart TD
    User["Client de démonstration"] --> APIGW["API Gateway"]
    APIGW --> API["Lambda · mini-API"]
    API <--> DB["DynamoDB · état et incidents"]
    API --> CW["CloudWatch · métrique et alarme"]
    CW --> EB["EventBridge · filtrage"]
    EB --> Q["SQS · file principale"]
    Q --> DISP["Lambda · dispatcher"]
    Q -. "échecs répétés" .-> DLQ["SQS · DLQ"]
    DISP --> SF["Step Functions · Standard"]
    SF --> DIAG["Lambda · diagnostic"]
    ECR["ECR · image Docker"] -. "image de déploiement" .-> DIAG
    DIAG --> SF
    SF --> REM["Lambda · remédiation conditionnelle"]
    REM --> DB
    SF --> REP["Lambda · rapport"]
    REP --> S3["S3 · rapports JSON"]
    REP --> DB
    SF --> SNS["SNS · notification opérateur"]
```

## 2. Schéma de traitement et de décision du workflow

```mermaid
flowchart TD
    Start["Workflow d'incident"] --> Diag["Lambda diagnostic · image ECR"]
    Diag --> Choice{"Mode observé ?"}
    Choice -->|degraded| Rem["Remédiation conditionnelle"]
    Choice -->|critical| Esc["Escalade sans action"]
    Choice -->|autre ou erreur| Review["Revue / anomalie technique"]
    Rem --> Report["Rapport S3 + DynamoDB"]
    Esc --> Report
    Review --> Report
    Report --> SNS["Notification SNS"]
```

L'image Docker est hébergée dans **ECR**, il fournit l'image à Lambda au moment du déploiement du composant diagnostic. Step Functions invoque ensuite la fonction Lambda déjà créée.

## 3. Composants AWS et responsabilité 


| Domaine | Composant / Service | Rôle et responsabilités dans SignalOps | Interactions / Compétences mises en pratique |
|---|---|---|---|
| Exposition d'API | **API Gateway** | Expose l'endpoint HTTP `GET /work` et transmet les requêtes à la mini-API. | Routage HTTP et intégration avec Lambda. |
| Logique applicative | **Lambda mini-API** | Lit le mode du service dans DynamoDB, retourne une réponse HTTP 200 ou 503 et émet une métrique en cas d'échec. | Exécution serverless, intégration API Gateway, accès DynamoDB et émission de métriques. |
| Persistance | **DynamoDB** | Stocke l'état du service (`healthy`, `degraded`, `critical`) ainsi que les métadonnées des incidents. | Lecture et écriture de données, gestion de l'état applicatif et mises à jour conditionnelles. |
| Observabilité | **CloudWatch** | Reçoit la métrique personnalisée `FailureCount`, évalue le seuil configuré et conserve les journaux d'exécution. | Création de métriques personnalisées, configuration d'alarmes, suivi des états et consultation des logs. |
| Gestion des événements | **EventBridge** | Détecte le changement d'état de l'alarme CloudWatch et filtre l'événement correspondant à l'alarme attendue. | Filtrage des événements et déclenchement d'actions automatisées. |
| Messagerie asynchrone | **SQS** | Reçoit et conserve temporairement les événements transmis par EventBridge avant leur traitement. | Découplage des composants, traitement asynchrone et gestion des messages. |
| Gestion des échecs | **SQS DLQ** | Isole les messages qui n'ont pas pu être traités après plusieurs tentatives. | Gestion des échecs, investigation et redrive manuel des messages. |
| Déclenchement du workflow | **Lambda dispatcher** | Récupère les messages SQS, vérifie les événements et démarre une exécution de Step Functions. | Intégration SQS-Lambda, validation des événements et limitation des exécutions en double. |
| Orchestration | **Step Functions Standard** | Coordonne le diagnostic, la décision, la remédiation éventuelle, la génération du rapport et la notification. | Workflows, choix de branches, retries, gestion des erreurs et suivi des exécutions. |
| Diagnostic | **Lambda diagnostic** | Analyse le contexte de l'incident, relit l'état du service dans DynamoDB et retourne un niveau de sévérité. | Traitement serverless et production d'un résultat structuré pour le workflow. |
| Conteneurisation | **Docker et Amazon ECR** | Docker sert à construire l'image de la Lambda de diagnostic ; ECR privé stocke cette image pour son déploiement. | Construction d'images, conteneurisation et publication dans un registre privé. |
| Remédiation | **Lambda remédiation** | Tente de rétablir automatiquement le service lorsque son état est `degraded`, avec une mise à jour conditionnelle dans DynamoDB. | Automatisation d'une action corrective et contrôle des conditions de remédiation. |
| Rapports d'incident | **Lambda rapport** | Génère le rapport de l'incident, archive son contenu dans S3 et enregistre ses métadonnées dans DynamoDB. | Agrégation des résultats, stockage d'objets et persistance des informations d'incident. |
| Stockage des rapports | **Amazon S3** | Conserve les rapports d'incident au format JSON. | Stockage durable d'artefacts et consultation des rapports. |
| Notifications | **Amazon SNS** | Diffuse le résumé de l'incident à l'opérateur par e-mail. | Publication de notifications et gestion des abonnements. |
| Sécurité et permissions | **IAM** | Définit les rôles et les politiques autorisant chaque composant à accéder uniquement aux ressources nécessaires. | Gestion des identités, permissions ciblées et principe du moindre privilège. |
| Journalisation et investigation | **CloudWatch Logs** | Centralise les journaux d'exécution des fonctions Lambda pour faciliter le suivi et le diagnostic. | Consultation des logs et investigation des erreurs. |

- CloudWatch **détecte** ; EventBridge **route** ; SQS **absorbe les interruptions** ; le dispatcher **identifie l'événement** ; Step Functions **orchestre**.
- DynamoDB stocke des **états consultables et modifiables sous condition** ; S3 stocke un **document d'incident**.
- SNS **communique** 
- ECR **stocke l'image** de diagnostic

Chaque service a ainsi une responsabilité identifiable.


## 4. Réseau et sécurité

Le point d'entrée exposé à Internet est uniquement l'API Gateway public. Il n'existe pas de serveur SSH, de bastion, de route directe vers DynamoDB ou S3 depuis le navigateur. Lambda utilise ses **permissions IAM** pour appeler les services ; aucun accès AWS n'est codé en dur. Les appels internes transitent via les API AWS. Un VPC sur mesure n'est pas nécessaire à ce laboratoire.



#  5. Contrats, métriques et données

Les exemples ci-dessous constituent un **contrat de lecture de l'architecture**, pas des preuves de sorties AWS déjà observées. Les champs précis des réponses Lambda doivent être rapprochés de leur implémentation avant publication de traces réelles.

## 5.1. Contrat HTTP

**Route de démonstration :** `GET /work` sur API Gateway HTTP API.

| État DynamoDB | Code HTTP attendu | Signification                                         |
| ------------- | -----------------:| ----------------------------------------------------- |
| `healthy`     | 200               | Mini-API disponible.                                  |
| `degraded`    | 503               | Dégradation volontaire, remédiation autorisée.        |
| `critical`    | 503               | Dégradation volontaire, intervention humaine requise. |

La réponse 503 est un code applicatif ; elle ne signifie pas nécessairement que Lambda ou AWS sont indisponibles.

## 5.2. État de la mini-API dans DynamoDB

**Table :** par convention `SignalOpsState` (clé de partition `pk`, type `String`). Le nom réel doit correspondre aux variables d'environnement du code.

```json
{
  "pk": "SERVICE#demo-api",
  "mode": "degraded"
}
```

Le mode est modifié manuellement depuis la console lors des tests. Les valeurs hors contrat doivent être rejetées ou traitées comme état non autorisé, jamais remédiées silencieusement.

La même table peut conserver les **métadonnées d'incident** via des clés `INCIDENT#...`; elle ne remplace pas un système de gestion des tickets.

## 5.3. Métrique CloudWatch

| Attribut                                 | Valeur cible                           |
| ---------------------------------------- | -------------------------------------- |
| Namespace                                | `SignalOpsDemo`                        |
| Metric name                              | `FailureCount`                         |
| Dimension                                | `Service=demo-api`                     |
| Valeur publiée à chaque requête en échec | `1`                                    |
| Statistique d'alarme                     | `Sum`                                  |
| Période d'évaluation                     | `60 secondes`                          |
| Seuil                                    | `>= 3`                                 |
| Périodes évaluées / Datapoints to alarm  | `1/1`                                  |
| Données manquantes                       | `notBreaching` pour le scénario de lab |

Les métriques personnalisées ne sont pas une analyse automatique des logs : **c'est l'application qui publie explicitement `FailureCount`**. Le seuil choisi sert à générer rapidement une démonstration et n'est pas calibré pour un vrai SLA.

## Trois états distincts
1. **État applicatif** : `healthy`, `degraded`, `critical`.
2. **État CloudWatch** : `OK`, `ALARM`, `INSUFFICIENT_DATA`.
3. **État métier de l'incident** : par exemple corrigé, escaladé ou erreur de traitement. Cela se distingue du statut **technique** d'une exécution Step Functions (`SUCCEEDED` / `FAILED`).
