"""Rôles de l'équipe LouhSira et droits associés (source unique de la matrice)."""

ROLES = (
    ("super_admin", "Super admin"),
    ("moderateur", "Modérateur"),
    ("conseiller", "Conseiller"),
    ("finance", "Finance"),
)

# code, libellé, rôles autorisés
PERMISSIONS = (
    ("moderate", "Valider ou refuser une annonce", {"super_admin", "moderateur"}),
    ("describe", "Modifier la description publique", {"super_admin", "moderateur"}),
    ("agencies", "Créer et suspendre une agence", {"super_admin", "conseiller"}),
    ("demands", "Traiter les demandes des visiteurs", {"super_admin", "moderateur", "conseiller"}),
    ("finance", "Consulter et facturer les commissions", {"super_admin", "finance"}),
    ("rates", "Modifier le barème", {"super_admin"}),
    ("team", "Gérer l’équipe et les rôles (administrateur principal)", {"super_admin"}),
    ("settings", "Modifier les paramètres du site", {"super_admin"}),
    ("audit", "Consulter le journal d’audit", {"super_admin", "moderateur", "finance"}),
)

_BY_CODE = {code: roles for code, _, roles in PERMISSIONS}


def allowed(role, permission):
    return role in _BY_CODE[permission]


def permissions_for(role):
    return {code: role in roles for code, _, roles in PERMISSIONS}
