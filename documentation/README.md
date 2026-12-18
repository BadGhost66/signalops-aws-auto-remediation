# SignalOps: Plateforme AWS de détection, d'orchestration et de réponse contrôlée aux incidents

**SignalOps est un projet pratique de mise en œuvre des services AWS autour du serverless, de la supervision et de la gestion automatisée des incidents qui a été pensé et construit par nous même.** Il a pour objectif de mettre en application plusieurs concepts du cloud, notamment les architectures serverless, la gestion des événements, l'orchestration des traitements, la surveillance des services et l'automatisation des interventions. Ce projet permet également de se familiariser avec différents services AWS et de comprendre comment ils peuvent être combinés pour concevoir une solution capable de détecter, traiter et suivre des incidents de manière structurée.


## Architecture cible

```mermaid
flowchart TD
    Client["Client de test"] --> Gateway["API Gateway HTTP API"]
    Gateway --> API["Lambda SignalOpsMiniAPI"]
    API --> DDB["DynamoDB · mode"]
    API --> Metric["CloudWatch · FailureCount"]
    Metric --> Alarm["Alarme · 3 erreurs / 60 s"]
    Alarm --> Bus["EventBridge · bus par défaut"]
    Bus --> Queue["SQS principale"]
    Queue --> Dispatcher["Lambda dispatcher"]
    Dispatcher --> StateMachine["Step Functions Standard"]
    StateMachine --> Outcome["Diagnostic → Décision → Rapport → SNS"]
```
Une mini-API dégradée émet une métrique, Amazon CloudWatch détecte le franchissement d'un seuil, et l'incident traverse une chaîne événementielle : routage, mise en file, orchestration, diagnostic, remédiation limitée, rapport et notification.


## Plan de la documentation

| fichier                                                        | description                                                                       |
| -------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| [Présentation](presentation.md) | Contexte, problème, proposition de valeur, objectifs et périmètre.            |
| [Architecture](architecture.md)        | Diagrammes, flux, décisions responsabilités, .             |
| [Déploiement](deploiement.md)             | grande lignes de deploiement |


> [!IMPORTANT]
> **Statut du projet : déploiement AWS non effectué.**
>
> Ce projet a fait l'objet d'un travail approfondi de conception, de préparation technique et de documentation. L'architecture, les configurations, les scripts et les procédures de déploiement ont été préparés. Cependant, le déploiement sur une infrastructure AWS réelle n'a pas pu être exécuté en raison d'un problème d'accès à mon compte AWS.
>
> Pour comprendre le contexte, le travail réalisé et les limites actuelles du projet, consultez le fichier **[À lire — Statut et périmètre du projet](./IMPORTANT_A_LIRE.md)**.

  