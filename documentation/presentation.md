# 01 — Présentation du projet

## 1. Contexte

Une application en production émet des signaux de santé : nombre d'erreurs, temps de réponse, disponibilité, charge, saturation. Une alarme CloudWatch peut prévenir une équipe lorsqu'un seuil est atteint. Mais cette alarme ne détermine pas, à elle seule, **quel diagnostic exécuter, si une action est autorisée, comment garantir la traçabilité et qui prévenir ensuite**.

SignalOps explore précisément cet intervalle entre **détection** et **prise en charge opérationnelle**. Son nom associe *Signal* (le symptôme observé) à *Ops* (le processus d'exploitation qui suit).

## 2. Problématique

> Comment concevoir, sur AWS, une chaîne capable de réceptionner un incident applicatif, de conserver son événement d'origine, d'exécuter un diagnostic reproductible et de choisir entre une correction limitée et une escalade humaine, tout en restant découplée, observable et réexécutable ?

## 3. Proposition de valeur

Une notification simple informe : « le service est en erreur ». SignalOps poursuit le travail :

1. l'événement est filtré et mis en file plutôt que confié à un seul appel synchrone ;
2. un orchestrateur applique une procédure connue ;
3. le diagnostic retourne un résultat structuré ;
4. une politique détermine si une action automatique est permise ;
5. un rapport et un message de synthèse rendent l'intervention vérifiable.

**Ce que SignalOps automatise :** le *triage initial* et une action de remédiation **définie à l'avance**. 
**Ce qu'il n'automatise pas :** une enquête causale générale, une prise de décision autonome risquée ou la réparation universelle de toute panne AWS.

## 4. Objectifs techniques

| Axe | Objectif | Critère de démonstration |
|---|---|---|
| Observation | Détecter les erreurs applicatives | Le mode dégradé génère une métrique et une alarme `ALARM`. |
| Découplage | Séparer producteurs et consommateurs | SQS conserve l'événement pendant une interruption du dispatcher. |
| Orchestration | Exécuter une procédure contrôlée | Historique Step Functions consultable pour chaque incident. |
| Réponse | Distinguer correctif et escalade | `degraded` est corrigé ; `critical` n'est pas modifié automatiquement. |
| Audit | Conserver une trace | Rapport S3 et enregistrement DynamoDB consultables. |
| Information | Alerter les intervenants | E-mail SNS lié à la décision du workflow. |
| Exploitabilité | Tester les échecs et les reprises | Tests DLQ, doublon, changement d'état et permissions. |


## 6. Conception

Le lab ne nécessite pas d'EC2 permanent, de VPC personnalisé, d'ALB ou de RDS. L'objectif est la **chaîne d'événements** et non l'hébergement d'une application volumineuse. API Gateway et Lambda suffisent pour créer un système testable. DynamoDB pilote les états et S3 conserve des rapports. La complexité se concentre sur les relations entre services, les IAM, les comportements d'échec et les preuves.

## 7. Périmètre et exclusions

Inclus : une API de simulation, métrique personnalisée, alarme, règle EventBridge, file principale + DLQ, dispatcher, Step Functions Standard, quatre fonctions Lambda au total ou plus selon la séparation du code (API, dispatcher, diagnostic, remédiation, rapport : **cinq fonctions**), image ECR pour le diagnostic, DynamoDB, S3, SNS, IAM.

Exclus : multi-région, multi-comptes, SIEM, ingestion de logs en continu, apprentissage automatique, authentification utilisateur finale, correction d'incidents de production, intégration PagerDuty/Slack, et Terraform.


