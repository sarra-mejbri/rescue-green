# Base PostgreSQL pour RESCUE GREEN

L'historique des interventions peut être stocké dans PostgreSQL. Sans configuration PostgreSQL,
l'application conserve son comportement actuel et utilise SQLite localement.

## Préparer la base locale

Dans PowerShell, ouvrez une session PostgreSQL avec un compte administrateur :

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -h 127.0.0.1 -d postgres
```

Dans `psql`, créez un rôle applicatif et une base. `\password` demande le secret sans le mettre dans
la commande SQL :

```text
CREATE ROLE rescue_green LOGIN;
\password rescue_green
CREATE DATABASE rescue_green OWNER rescue_green;
```

Configurez l'URL de connexion dans le terminal qui lancera Streamlit :

```powershell
$password = Read-Host "Mot de passe PostgreSQL"
$encodedPassword = [uri]::EscapeDataString($password)
$env:RESCUE_GREEN_DATABASE_URL = "postgresql://rescue_green:$encodedPassword@127.0.0.1:5432/rescue_green"
Remove-Variable password, encodedPassword
```

Les caractères spéciaux du mot de passe doivent être encodés dans l'URL. Au premier accès,
l'application crée la table `missions` avec le schéma de [schema_postgresql.sql](./schema_postgresql.sql).
Le fichier SQL peut aussi être appliqué manuellement après connexion à la base :

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U rescue_green -h 127.0.0.1 -d rescue_green -f app\schema_postgresql.sql
```

Puis, depuis la racine du projet :

```powershell
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\streamlit.exe run app\app.py
```

Une URL PostgreSQL configurée mais incorrecte produit une erreur visible ; l'application ne bascule
pas silencieusement vers SQLite. L'historique SQLite existant n'est pas migré automatiquement.
