"""Glossaire Réseaux & Télécoms pour Whisper, traduction et prononciation Piper TTS."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .config import CUSTOM_GLOSSARY_PATH

DOMAIN_GLOSSARIES: dict[str, str] = {
    "network_telecom": "Réseaux et Télécoms",
    "general": "Général",
}

MAX_CUSTOM_GLOSSARY_ENTRIES = 200

# Amorce concise (< 220 tokens) pour guider Whisper sur les sigles et commandes réseaux/télécoms
_NETWORK_WHISPER_PROMPT_EN = (
    "Networking and telecommunications lecture: OSPF, OSPFv2, OSPFv3, BGP, EIGRP, IS-IS, RIP, "
    "MPLS, VLAN, VXLAN, VRF, STP, RSTP, LACP, HSRP, VRRP, GLBP, NAT, PAT, DHCP, DNS, HTTP, HTTPS, "
    "TCP, UDP, ICMP, IPv4, IPv6, IPsec, GRE, DMVPN, SD-WAN, ACL, QoS, VoIP, SIP, RTP, SSH, SNMP, "
    "NTP, Syslog, RADIUS, TACACS+, Cisco IOS, Router ID, Area 0, LSA, LSDB, DR, BDR, ABR, ASBR, "
    "MTU, TTL, CIDR, ARP, MAC, LAN, WAN, WLAN, Wi-Fi, 4G, 5G, LTE, SFP, PoE."
)

_NETWORK_WHISPER_PROMPT_FR = (
    "Cours réseaux et télécoms : OSPF, OSPFv2, OSPFv3, BGP, EIGRP, IS-IS, MPLS, VLAN, VXLAN, "
    "VRF, STP, RSTP, LACP, NAT, PAT, DHCP, DNS, TCP/IP, IPv4, IPv6, IPsec, VPN, SD-WAN, QoS, "
    "VoIP, SIP, SSH, SNMP, ACL, RADIUS, TACACS+, Cisco IOS, routeur, commutateur, masque de sous-réseau."
)

# Normalisation exacte de la casse des acronymes techniques après Whisper ou traduction
_CANONICAL_ACRONYMS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bospfv3\b", re.IGNORECASE), "OSPFv3"),
    (re.compile(r"\bospfv2\b", re.IGNORECASE), "OSPFv2"),
    (re.compile(r"\b(?:o\.?\s*s\.?\s*p\.?\s*f\.?|ospf)\b", re.IGNORECASE), "OSPF"),
    (re.compile(r"\b(?:e\.?\s*i\.?\s*g\.?\s*r\.?\s*p\.?|eigrp)\b", re.IGNORECASE), "EIGRP"),
    (re.compile(r"\bbgp4\b", re.IGNORECASE), "BGP4"),
    (re.compile(r"\bbgp\b", re.IGNORECASE), "BGP"),
    (re.compile(r"\bis-is\b", re.IGNORECASE), "IS-IS"),
    (re.compile(r"\bmpls\b", re.IGNORECASE), "MPLS"),
    (re.compile(r"\bvxlan\b", re.IGNORECASE), "VXLAN"),
    (re.compile(r"\bv-?lans?\b", re.IGNORECASE), "VLAN"),
    (re.compile(r"\bvrf\b", re.IGNORECASE), "VRF"),
    (re.compile(r"\brstp\b", re.IGNORECASE), "RSTP"),
    (re.compile(r"\bmstp\b", re.IGNORECASE), "MSTP"),
    (re.compile(r"\bstp\b", re.IGNORECASE), "STP"),
    (re.compile(r"\blacp\b", re.IGNORECASE), "LACP"),
    (re.compile(r"\bpagp\b", re.IGNORECASE), "PAgP"),
    (re.compile(r"\bhsrp\b", re.IGNORECASE), "HSRP"),
    (re.compile(r"\bvrrp\b", re.IGNORECASE), "VRRP"),
    (re.compile(r"\bglbp\b", re.IGNORECASE), "GLBP"),
    (re.compile(r"\bipv4\b", re.IGNORECASE), "IPv4"),
    (re.compile(r"\bipv6\b", re.IGNORECASE), "IPv6"),
    (re.compile(r"\bipsec\b", re.IGNORECASE), "IPsec"),
    (re.compile(r"\btcp/ip\b", re.IGNORECASE), "TCP/IP"),
    (re.compile(r"\bdmvpn\b", re.IGNORECASE), "DMVPN"),
    (re.compile(r"\bsd-wan\b", re.IGNORECASE), "SD-WAN"),
    (re.compile(r"\bvoip\b", re.IGNORECASE), "VoIP"),
    (re.compile(r"\bqos\b", re.IGNORECASE), "QoS"),
    (re.compile(r"\btacacs\+", re.IGNORECASE), "TACACS+"),
    (re.compile(r"\bradius\b", re.IGNORECASE), "RADIUS"),
    (re.compile(r"\bdhcp\b", re.IGNORECASE), "DHCP"),
    (re.compile(r"\bdns\b", re.IGNORECASE), "DNS"),
    (re.compile(r"\bicmp\b", re.IGNORECASE), "ICMP"),
    (re.compile(r"\bhttps\b", re.IGNORECASE), "HTTPS"),
    (re.compile(r"\bhttp\b", re.IGNORECASE), "HTTP"),
    (re.compile(r"\bsnmp\b", re.IGNORECASE), "SNMP"),
    (re.compile(r"\bsmtp\b", re.IGNORECASE), "SMTP"),
    (re.compile(r"\bsftp\b", re.IGNORECASE), "SFTP"),
    (re.compile(r"\btftp\b", re.IGNORECASE), "TFTP"),
    (re.compile(r"\bssh\b", re.IGNORECASE), "SSH"),
    (re.compile(r"\bssl\b", re.IGNORECASE), "SSL"),
    (re.compile(r"\btls\b", re.IGNORECASE), "TLS"),
    (re.compile(r"\bvpn\b", re.IGNORECASE), "VPN"),
    (re.compile(r"\bwlan\b", re.IGNORECASE), "WLAN"),
    (re.compile(r"\bwi-?fi\b", re.IGNORECASE), "Wi-Fi"),
    (re.compile(r"\bssid\b", re.IGNORECASE), "SSID"),
    (re.compile(r"\bcidr\b", re.IGNORECASE), "CIDR"),
    (re.compile(r"\blsdb\b", re.IGNORECASE), "LSDB"),
    (re.compile(r"\blsa\b", re.IGNORECASE), "LSA"),
    (re.compile(r"\basbr\b", re.IGNORECASE), "ASBR"),
    (re.compile(r"\bbdr\b", re.IGNORECASE), "BDR"),
    (re.compile(r"\babr\b", re.IGNORECASE), "ABR"),
    (re.compile(r"\bmtu\b", re.IGNORECASE), "MTU"),
    (re.compile(r"\bttl\b", re.IGNORECASE), "TTL"),
    (re.compile(r"\barp\b", re.IGNORECASE), "ARP"),
    (re.compile(r"\bacl\b", re.IGNORECASE), "ACL"),
    (re.compile(r"\bnat\b", re.IGNORECASE), "NAT"),
    (re.compile(r"\bpat\b", re.IGNORECASE), "PAT"),
    (re.compile(r"\btcp\b", re.IGNORECASE), "TCP"),
    (re.compile(r"\budp\b", re.IGNORECASE), "UDP"),
    (re.compile(r"\bgre\b", re.IGNORECASE), "GRE"),
    (re.compile(r"\bppp\b", re.IGNORECASE), "PPP"),
    (re.compile(r"\bpppoe\b", re.IGNORECASE), "PPPoE"),
    (re.compile(r"\bsip\b", re.IGNORECASE), "SIP"),
    (re.compile(r"\brtp\b", re.IGNORECASE), "RTP"),
    (re.compile(r"\bpoe\b", re.IGNORECASE), "PoE"),
    (re.compile(r"\bcli\b", re.IGNORECASE), "CLI"),
    (re.compile(r"\bios\b", re.IGNORECASE), "IOS"),
]

# Règles de prononciation française vérifiées sur Piper (fr_FR-siwis-medium)
# Objectif : empêcher Piper de lire "OSPF" -> "orspe", "EIGRP" -> "égrpe", "VLAN" -> "vlan"
_FR_TTS_REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bOSPFv3\b", re.IGNORECASE), "O S P F vé 3"),
    (re.compile(r"\bOSPFv2\b", re.IGNORECASE), "O S P F vé 2"),
    (re.compile(r"\bOSPF\b", re.IGNORECASE), "O S P F"),
    (re.compile(r"\bEIGRP\b", re.IGNORECASE), "euh I G R P"),
    (re.compile(r"\bIS-IS\b", re.IGNORECASE), "I S I S"),
    (re.compile(r"\bBGP4\b", re.IGNORECASE), "B G P 4"),
    (re.compile(r"\bBGP\b", re.IGNORECASE), "B G P"),
    (re.compile(r"\bMPLS\b", re.IGNORECASE), "M P L S"),
    (re.compile(r"\bVXLAN\b", re.IGNORECASE), "V X lane"),
    (re.compile(r"\bVLANs?\b", re.IGNORECASE), "vé lane"),
    (re.compile(r"\bWLAN\b", re.IGNORECASE), "double vé lane"),
    (re.compile(r"\bSD-WAN\b", re.IGNORECASE), "S D ouane"),
    (re.compile(r"\bWAN\b", re.IGNORECASE), "ouane"),
    (re.compile(r"\bLAN\b", re.IGNORECASE), "lane"),
    (re.compile(r"\bWi-?Fi\b", re.IGNORECASE), "oui fi"),
    (re.compile(r"\bIPv4\b", re.IGNORECASE), "I P vé 4"),
    (re.compile(r"\bIPv6\b", re.IGNORECASE), "I P vé 6"),
    (re.compile(r"\bIPsec\b", re.IGNORECASE), "I P sec"),
    (re.compile(r"\bTCP/IP\b", re.IGNORECASE), "T C P I P"),
    (re.compile(r"\bVoIP\b", re.IGNORECASE), "voix sur I P"),
    (re.compile(r"\bQoS\b", re.IGNORECASE), "Q O S"),
    (re.compile(r"\bTACACS\+", re.IGNORECASE), "tacacs plus"),
    (re.compile(r"\bWPA2\b", re.IGNORECASE), "double vé P A 2"),
    (re.compile(r"\bWPA3\b", re.IGNORECASE), "double vé P A 3"),
    (re.compile(r"\bPAgP\b", re.IGNORECASE), "P A G P"),
    (re.compile(r"\bPoE\b", re.IGNORECASE), "P O euh"),
    (re.compile(r"\bPPPoE\b", re.IGNORECASE), "P P P O euh"),
    (re.compile(r"\bGb/s\b|\bGbps\b|\bGbit/s\b", re.IGNORECASE), "gigabits par seconde"),
    (re.compile(r"\bMb/s\b|\bMbps\b|\bMbit/s\b", re.IGNORECASE), "mégabits par seconde"),
    (re.compile(r"\bkb/s\b|\bkbps\b|\bkbit/s\b", re.IGNORECASE), "kilobits par seconde"),
    (re.compile(r"\bGHz\b", re.IGNORECASE), "gigahertz"),
    (re.compile(r"\bMHz\b", re.IGNORECASE), "mégahertz"),
    (re.compile(r"\bkHz\b", re.IGNORECASE), "kilohertz"),
    (re.compile(r"\b([0-9]+)\s*ms\b"), r"\1 millisecondes"),
    (re.compile(r"\b([2-6])G\b"), r"\1 G"),
    (re.compile(r"\bMAC\b"), "mac"),
    (re.compile(r"\bIP\b"), "I P"),
]

# Mots français courants en majuscules à ne PAS épeler lettre par lettre
_FR_COMMON_UPPER_WORDS = {
    "A", "AU", "AUX", "AVEC", "BIEN", "CAR", "CE", "CES", "CETTE", "DANS", "DE", "DES",
    "DONC", "DU", "ELLE", "ELLES", "EN", "EST", "ET", "EU", "IL", "ILS", "LA", "LE",
    "LES", "LEUR", "MA", "MAIS", "ME", "MES", "MON", "NE", "NI", "NON", "NOS", "NOUS",
    "ON", "OR", "OU", "OUI", "PAR", "PAS", "PLUS", "POUR", "QUE", "QUI", "SA", "SANS",
    "SE", "SES", "SI", "SON", "SONT", "SUR", "TA", "TES", "TON", "TOUT", "TRES", "TU",
    "UN", "UNE", "VOS", "VOUS", "Y", "FR", "EN", "ES", "DE", "IT", "PT", "NL", "RU", "AR",
}

_FR_LETTER_SOUNDS = {
    "E": "euh",
    "W": "double vé",
    "Y": "i grek",
}


def sanitize_custom_glossary(entries: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    """Nettoie, borne et déduplique les entrées du dictionnaire personnalisé."""
    if not entries:
        return []
    dedup: dict[str, dict[str, str]] = {}
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        term = " ".join(str(raw.get("term", "")).strip().split())[:80]
        if not term:
            continue
        translation = " ".join(str(raw.get("translation", "")).strip().split())[:120]
        pronunciation = " ".join(str(raw.get("pronunciation", "")).strip().split())[:120]
        dedup[term.lower()] = {
            "term": term,
            "translation": translation,
            "pronunciation": pronunciation,
        }
        if len(dedup) >= MAX_CUSTOM_GLOSSARY_ENTRIES:
            break
    return list(dedup.values())


def parse_custom_glossary_json(raw: str | None) -> list[dict[str, str]]:
    """Parse et valide une chaîne JSON représentant le dictionnaire personnalisé."""
    if not raw or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("Format JSON du dictionnaire personnalisé invalide.") from exc
    if not isinstance(parsed, list):
        raise ValueError("Le dictionnaire personnalisé doit être une liste d'entrées.")
    return sanitize_custom_glossary(parsed)


def load_custom_glossary(path: Path | None = None) -> list[dict[str, str]]:
    """Charge le dictionnaire personnalisé depuis le disque (ou liste vide)."""
    target = path or CUSTOM_GLOSSARY_PATH
    if not target.exists():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return sanitize_custom_glossary(data)
    except Exception:
        pass
    return []


def save_custom_glossary(entries: list[dict[str, Any]], path: Path | None = None) -> list[dict[str, str]]:
    """Sauvegarde le dictionnaire personnalisé nettoyé sur disque."""
    cleaned = sanitize_custom_glossary(entries)
    target = path or CUSTOM_GLOSSARY_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2), encoding="utf-8")
    return cleaned


def _apply_exact_term_map(text: str, mapping: dict[str, str]) -> str:
    """Remplace en une seule passe (insensible à la casse) chaque clé par sa cible exacte."""
    if not text or not mapping:
        return text
    ordered_keys = sorted(mapping.keys(), key=len, reverse=True)
    pattern = re.compile(
        r"(?<!\w)(" + "|".join(re.escape(k) for k in ordered_keys) + r")(?!\w)",
        re.IGNORECASE,
    )
    return pattern.sub(lambda m: mapping[m.group(1).lower()], text)


def get_whisper_initial_prompt(
    source_lang: str,
    domain: str = "network_telecom",
    custom_entries: list[dict[str, str]] | None = None,
) -> str | None:
    """Retourne un prompt d'amorçage Whisper adapté au domaine et au dictionnaire perso."""
    base: str | None = None
    if domain == "network_telecom":
        base = _NETWORK_WHISPER_PROMPT_FR if source_lang == "fr" else _NETWORK_WHISPER_PROMPT_EN

    terms = [e["term"] for e in sanitize_custom_glossary(custom_entries)[:40]]
    if not terms:
        return base
    joined = ", ".join(terms)
    if base:
        return f"{base} Custom terms: {joined}."
    return f"Key terms: {joined}."


def normalize_technical_terms(
    text: str,
    domain: str = "network_telecom",
    custom_entries: list[dict[str, str]] | None = None,
    apply_translation: bool = False,
) -> str:
    """Normalise la casse des sigles et applique les règles du dictionnaire perso."""
    if not text:
        return text
    out = text
    if domain == "network_telecom":
        for pattern, repl in _CANONICAL_ACRONYMS:
            out = pattern.sub(repl, out)

    cleaned = sanitize_custom_glossary(custom_entries)
    if cleaned:
        term_map: dict[str, str] = {}
        for entry in cleaned:
            target = entry["translation"] if (apply_translation and entry["translation"]) else entry["term"]
            term_map[entry["term"].lower()] = target
            if apply_translation and entry["translation"]:
                term_map[entry["translation"].lower()] = entry["translation"]
        out = _apply_exact_term_map(out, term_map)
    return out


def _spell_acronym(token: str, lang: str) -> str:
    if lang == "fr":
        parts = [_FR_LETTER_SOUNDS.get(ch, ch) for ch in token]
        return " ".join(parts)
    return " ".join(list(token))


def format_for_tts(
    text: str,
    target_lang: str = "fr",
    domain: str = "network_telecom",
    custom_entries: list[dict[str, str]] | None = None,
) -> str:
    """Prépare un texte traduit pour la synthèse vocale Piper sans altérer les sous-titres."""
    if not text:
        return text
    cleaned = sanitize_custom_glossary(custom_entries)
    if domain != "network_telecom" and not cleaned:
        return text

    out = normalize_technical_terms(
        text,
        domain=domain,
        custom_entries=cleaned,
        apply_translation=True,
    )

    # Remplacements de prononciation du dictionnaire perso (protégés par jetons contre toute réécriture)
    placeholders: dict[str, str] = {}
    if cleaned:
        pron_map: dict[str, str] = {}
        for entry in cleaned:
            pron = entry["pronunciation"]
            if not pron:
                continue
            token = f"__CTTS_{len(placeholders)}__"
            placeholders[token] = pron
            pron_map[entry["term"].lower()] = token
            if entry["translation"]:
                pron_map[entry["translation"].lower()] = token
        if pron_map:
            out = _apply_exact_term_map(out, pron_map)

    if domain == "network_telecom":
        if target_lang == "fr":
            for pattern, repl in _FR_TTS_REPLACEMENTS:
                out = pattern.sub(repl, out)

        # Épelle tout sigle technique restant en majuscules (2 à 5 lettres, ex: BGP, VRF, ACL, CDP, LLDP)
        def _replace_upper(match: re.Match[str]) -> str:
            word = match.group(0)
            if word in _FR_COMMON_UPPER_WORDS:
                return word
            return _spell_acronym(word, target_lang)

        out = re.sub(r"\b[A-Z]{2,5}\b", _replace_upper, out)

    for token, pron in placeholders.items():
        out = out.replace(token, pron)
    return " ".join(out.split())
