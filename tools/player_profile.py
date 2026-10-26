"""Métadonnées de la fiche joueur, indépendantes des sprites et des statistiques."""
GENDERS={'Comme le modèle':None,'Garçon':1,'Fille':2,'Non renseigné':0}
GRADES={'Comme le modèle':None,'Aucune classe':0,'6e (12 ans)':12,'5e (13 ans)':13,'4e (14 ans)':14,'3e (15 ans)':15}

# Combinaisons présentes dans les 2063 fiches de la ROM d'origine. Le premier
# octet commande notamment la variante du corps 2D ; les deux octets forment
# avec la tenue la clé du corps 3D.
BODY_SHAPES={
    'Comme le modèle':None,
    'Mark Evans — standard':(0,0),
    'Axel Blaze — col relevé':(0,1),
    'Jim Wraith — grande taille':(0,4),
    'Nelly Raimon — gabarit fille':(0,5),
    'Jack Wallside — corpulent':(1,0),
    'Peter Drent — corpulent, variante':(1,2),
    'Tod Ironside — petit':(2,0),
}


def body_model_key(unit_record,wear_record):
    """Native p%cb%02d%02d%02d loader (overlay15 0x021360DC).

    The active team's wear record can replace the player's default wear row.
    These are native shape/build codes, not the player's age at +0x53.
    """
    if len(unit_record)!=96 or len(wear_record)!=12:raise ValueError('Fiche joueur ou tenue invalide.')
    return wear_record[8]*10000+unit_record[0x54]*100+unit_record[0x4e]


def validate_values(gender=None,age=None,school=None,body_shape=None):
    if gender is not None and (not isinstance(gender,int) or gender not in (0,1,2)):
        raise ValueError('Sexe invalide.')
    for value in (age,school):
        if value is not None and (not isinstance(value,int) or not 0<=value<=255):
            raise ValueError('Métadonnée hors limites.')
    if body_shape is not None and tuple(body_shape) not in BODY_SHAPES.values():
        raise ValueError('Gabarit inconnu dans la ROM d’origine.')


def apply_profile(unitbase,school_data,index,gender=None,age=None,school=None,body_shape=None):
    validate_values(gender,age,school,body_shape)
    if not 0<=index<len(unitbase)//96 or index>=len(school_data):
        raise ValueError('Emplacement de joueur invalide.')
    output=bytearray(unitbase)
    schools=bytearray(school_data)
    if gender is not None:output[index*96+0x52]=gender
    if age is not None:output[index*96+0x53]=int(age)
    if body_shape is not None:
        output[index*96+0x4e]=body_shape[1]
        output[index*96+0x54]=body_shape[0]
    if school is not None:schools[index]=int(school)
    return output,schools
