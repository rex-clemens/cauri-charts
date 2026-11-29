-- « Se connecter avec Sydra » : lien entre un compte Cauri et un compte Sydra (créée aussi à la volée par core/backoffice/sso_sydra.py)
CREATE TABLE IF NOT EXISTS sydra_liens (
    user_id BIGINT PRIMARY KEY,
    sydra_id VARCHAR(40) UNIQUE NOT NULL,
    lie_le TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
