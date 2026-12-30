"""Sorts comments into themes by keywords, in English and Portuguese. Simple on purpose: anyone can
read the list and see why a comment landed where it did."""

import re

WORDS = {
    "Workload": "workload overwork overtime stress burnout pressure busy understaffed hours carga sobrecarga estresse "
                "pressão exaust hora",
    "Growth": "grow career promot training learn course next step develop carreira cresc promoç treinamento aprend curso",
    "Leadership": "manager leader boss management director supervisor chefe líder lider gestor gerente gestão diretor",
    "Tools": "tool software system computer laptop scanner equipment ferramenta sistema computador equipamento",
    "Communication": "communicat inform meeting email announce hear about told notice comunica informa reuni avis",
    "Pay": "salary pay wage bonus benefit raise salári remunera benefíci bônus aumento",
    "Team": "team colleague coworker together equipe time colega junt",
    "Service": "service support quality delivery deadline product atendimento suporte qualidade entrega prazo produto",
}
PATTERNS = {theme: re.compile(r"\b(" + "|".join(map(re.escape, words.split())) + ")", re.IGNORECASE)
            for theme, words in WORDS.items()}


def theme_of(comment: str) -> str:
    """The theme with the most different keywords. The order above breaks ties."""
    hits = {theme: len({word.lower() for word in pattern.findall(comment)}) for theme, pattern in PATTERNS.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] else "Other"
