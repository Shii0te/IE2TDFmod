"""Native recruitment scenes with one, two or three required victories."""

# Native IDs: Caine has two successive wins; Mach has three. Their scripts
# already manage save-state progression, retries and the final recruitment.
SCENE_BY_VICTORIES = {2: 328, 3: 301}

# Identifiants et intitulés présents dans logic/fr/gamerule.dat (288 octets
# par règle). 0 conserve le comportement du modèle de recrutement.
RULES = {
    21: 'Marquez 1 but avant la fin',
    22: 'Défendez le but jusqu’au bout',
    23: 'Interceptez le ballon',
    24: 'Conservez le ballon',
    25: 'Gagnez avec 2 buts d’écart',
    26: 'Marquez 1 but en premier',
    29: 'Gagnez avec 3 buts d’écart',
}
RULE_CHOICES = ('Comme le modèle',) + tuple(RULES.values())


def rule_from_choice(choice):
    if choice in (None, '', 'Comme le modèle'):
        return None
    for key, name in RULES.items():
        if choice == name:
            return key
    raise ValueError('Choisis une règle de défi proposée par le jeu.')


def choice_from_rule(rule):
    if rule is None:
        return 'Comme le modèle'
    if rule not in RULES:
        raise ValueError('Règle de défi inconnue.')
    return RULES[rule]


def rules_for_item(item):
    """Read per-round rules, including projects saved with one shared rule."""
    count=int(item.get('challenge_count',1))
    if count not in (1,2,3):
        raise ValueError('Le recrutement exige de 1 à 3 défis.')
    rules=item.get('challenge_rules')
    if rules is None:
        rules=[item.get('challenge_rule')]*count
    if not isinstance(rules,list) or len(rules)!=count:
        raise ValueError('Le nombre d’objectifs ne correspond pas aux défis.')
    if any(rule is not None and rule not in RULES for rule in rules):
        raise ValueError('Objectif de défi inconnu.')
    return rules

LABELS = {
    1: {
        4: '4. Première rencontre :', 5: '5. Proposition de défi :',
        6: '6. Défi accepté :', 7: '7. Défi refusé :',
        8: '8. Nouvelle rencontre :', 9: '9. Réaction à la victoire :',
        10: "10. Rejoint l'équipe :", 11: '11. Réaction à la défaite :',
    },
    2: {
        4: '4. Première rencontre :', 5: '5. Proposition de défi :',
        6: '6. Défi accepté :', 7: '7. Défi refusé :',
        8: '8. Nouvelle rencontre :', 9: '9. Première victoire :',
        10: "10. Deuxième victoire / rejoint l'équipe :",
        11: '11. Réaction à la défaite :',
    },
    3: {
        4: '4. Première rencontre :', 5: '5. Proposition de défi :',
        6: '6. Défi accepté :', 7: '7. Défi refusé :',
        8: '8. Nouvelle rencontre :', 9: '9. Première victoire :',
        10: '10. Deuxième victoire :',
        11: "11. Troisième victoire / rejoint l'équipe :",
        12: '12. Réaction à la défaite :',
    },
}

DEFAULT_EXTRA_TEXTS = {
    2: {
        9: "Vous avez gagné cette manche!\nMais il en reste une autre.",
        10: "Deux victoires! Je rejoins\nvotre équipe.",
        11: "Cette manche est pour moi.\nRevenez essayer!",
    },
    3: {
        9: "Vous avez gagné la première manche!\nIl en reste encore deux.",
        10: "Vous avez gagné la deuxième manche!\nUne dernière victoire et je vous rejoins.",
        11: "Trois victoires! Je rejoins\nvotre équipe.",
        12: "Cette manche est pour moi.\nRevenez essayer!",
    },
}


def scene_for(victories, selected_scene):
    victories = int(victories)
    if victories not in LABELS:
        raise ValueError('Choisis 1, 2 ou 3 défis à gagner.')
    return selected_scene if victories == 1 else SCENE_BY_VICTORIES[victories]
