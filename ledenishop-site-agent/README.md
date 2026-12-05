# ledenishop-site-agent

Agent d'administration WooCommerce/WordPress (Ledenishop.fr) avec le Mistral Agents SDK.
Outils fixes uniquement (aucun code arbitraire), permission_mode="ask" : chaque action
est soumise à approbation dans la conversation.

Identifiants lus depuis les variables d'environnement WP_BASE_URL, WC_CONSUMER_KEY,
WC_CONSUMER_SECRET (secrets du workspace Mistral, jamais dans le code).
