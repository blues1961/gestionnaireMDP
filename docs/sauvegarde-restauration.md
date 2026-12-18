# Sauvegarde et restauration — exigences de validation

Cette note reprend les exigences utiles des anciennes notes Obsidian. Elle complète le [guide de déploiement](deployment.md), le [workflow développeur](../README_DEV.md) et le [modèle de menace](threat-model.md) ; elle ne certifie pas une restauration déjà testée.

## Périmètre courant

Une restauration lisible nécessite une sauvegarde PostgreSQL et la bonne clé utilisateur. La clé déchiffrée reste en mémoire ; son enveloppe chiffrée associée au compte est incluse dans la base et reste exportable indépendamment. La sauvegarde de base ne remplace pas cet export indépendant. Aucun modèle serveur KeyCheck ne fait partie du contrat actuel : la vérification se fait dans le frontend.

Protéger séparément les sauvegardes de base, les exports de clé et la configuration d’exploitation non versionnée nécessaire au redéploiement. Exclure de Git les données réelles, exports, cookies et fichiers temporaires sensibles. Les sauvegardes de base contiennent des métadonnées lisibles et doivent être protégées même si les secrets de voûte sont chiffrés.

## Commandes standard

- `make backup` : exporte `mdp_pg_db` avec `pg_dump` en SQL gzip dans `backup/`, au format `mdp_db-YYYYMMDD_HHMMSS.sql.gz`.
- `make pull-prod-db` : en développement seulement, consulte `/opt/apps/mdp/backup/` sur Linode via SSH, récupère la dernière archive canonique valide et vérifie son SHA-256. Aucun dump n’est créé sur Linode et aucune restauration n’est déclenchée. Un fichier différent du même nom n’est pas écrasé.
- `make restore` : en développement seulement et après confirmation, restaure l’archive sélectionnée dans `mdp_pg_db` en une transaction PostgreSQL. Si une récupération vient d’être faite, c’est l’archive récupérée qui est sélectionnée; on peut aussi indiquer explicitement `FILE=backup/mdp_db-YYYYMMDD_HHMMSS.sql.gz`. Utiliser uniquement des archives de confiance créées par le flux prévu.

### Avant tout essai réel

Confirmer `.env → .env.dev`, `make check` et `make ps`. Préserver l’état de développement par une sauvegarde préalable validée. Les dumps et les fichiers de restauration doivent rester hors Git, Syncthing et Restic documentaire. En développement, les trois commandes nécessitent un lien local `backup` vers le répertoire privé `~/.local/state/postgres-backup/mdp` (droits 700 sur lui et son dossier parent). Si `backup/` existe déjà, préserver ses archives et vérifier leurs empreintes avant de déplacer le dossier vers le stockage privé et de créer le lien local; ne pas écraser un dossier existant. En production, `make backup` exige un dossier réel `backup/` appartenant au compte de déploiement et de mode 700. Ne pas utiliser de données réelles dans un environnement qui peut envoyer des notifications ou déclencher d’autres actions externes. Ne jamais demander ou consigner la phrase de déverrouillage.

Après restauration, vérifier les tables, les droits, les index et les migrations, puis tester l’application avant de considérer l’opération validée. Une ancienne sauvegarde sans `api_keyenvelope` ne recrée aucune clé par les seules migrations. Un export chiffré indépendant compatible demeure nécessaire dans ce cas.

## L’ancienne base `mdp_prod`

Elle est distincte de la base canonique `mdp_pg_db`, utilise une autre collation et contient des tables avec des données historiques. Les anciens fichiers Compose employaient `mdp_prod` comme nom de projet, sans preuve qu’ils aient créé cette base. Aucun consommateur actif n’a été observé lors du contrôle ponctuel, ce qui ne prouve pas l’absence d’usages intermittents. Le rôle applicatif actuel ne permet pas de comparer ses lignes à la base canonique.

La conserver intacte jusqu’à l’examen privilégié des différences et dépendances, à la mise en lieu sûr d’une **sauvegarde ponctuelle** validée par restauration, puis à l’autorisation explicite de retrait. Aucun abonnement de sauvegarde automatique ne doit être ajouté pour cette base historique. Conserver les anciennes archives sans les sélectionner automatiquement; les deux gzip vides de février 2026 ne sont pas restaurables.

## Enveloppe de clé chiffrée

Inclure `api_keyenvelope` dans les sauvegardes de base tout en gardant un export chiffré indépendant. Tester ensemble données, version d’enveloppe et phrase de passe. Ne jamais ajouter la clé déchiffrée ou la phrase de passe aux sauvegardes serveur. La réinitialisation du compte ne doit pas promettre de récupération de la phrase de passe de chiffrement.

Voir [migration, reprise et déploiement Linode](gestion-cle-chiffree.md). Le test automatisé de sérialisation/restauration de fixtures ne certifie pas une restauration PostgreSQL complète en production.
