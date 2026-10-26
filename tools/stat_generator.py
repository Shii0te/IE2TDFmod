"""Génération éditoriale de profils ; indépendante des données originales du jeu."""
import random

LEVELS={'Débutant':0.75,'Moyen':0.9,'Bon':1.0,'Très bon':1.13,'Exceptionnel':1.25}
BASES={
    'GK':(40,78,70,62,56,82,76),
    'DF':(45,76,80,58,60,74,72),
    'MF':(72,60,48,74,70,64,62),
    'FW':(82,70,42,66,75,72,58),
}
STATS=('Frappe','Puissance','Defense','Precision','Vitesse','Hargne','Endurance')
ASSETS={
    'Frappe':{'Frappe':14},
    'Dribble':{'Precision':10,'Puissance':4},
    'Vitesse':{'Vitesse':14},
    'Défense':{'Defense':14},
    'Puissance':{'Puissance':14},
    'Précision':{'Precision':14},
    'Mental':{'Hargne':14},
    'Endurance':{'Endurance':14},
}

def generate(role,level,assets=(),rng=None):
    if role not in BASES or level not in LEVELS or any(a not in ASSETS for a in assets):
        raise ValueError('Profil de génération inconnu.')
    rng=rng or random.Random()
    bonuses={key:0.0 for key in STATS}
    for asset in set(assets):
        for key,value in ASSETS[asset].items():bonuses[key]+=value
    # Les atouts répartissent le potentiel ; le niveau général fixe sa force.
    average=sum(bonuses.values())/len(STATS)
    factor=LEVELS[level]
    variation=rng.uniform(-0.015,0.015)
    result={}
    for key,base in zip(STATS,BASES[role]):
        maximum=max(20,min(120,round((base+bonuses[key]-average)*factor*(1+variation)+rng.randint(-2,2))))
        start=max(1,round(maximum*0.2)+rng.randint(-1,1))
        curve=1 if base>=64 else 2 if base>=55 else 4
        result[key]=(min(start,maximum),maximum,curve)
    for key,base in [('PE',200 if role=='GK' else 198 if role=='DF' else 190),('PT',150 if role in ('GK','MF') else 145)]:
        maximum=round(base*factor*(1+variation))+rng.randint(-3,3)
        result[key]=(round(maximum*(0.27 if key=='PE' else 0.35)),maximum,1)
    return result
