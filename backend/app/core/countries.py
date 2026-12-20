"""Every country and territory in ISO 3166-1, with one display name each, and one way to normalize input.

"Pakistan", "PK", "PAK", "pakistan" and "Islamic Republic of Pakistan" all become "Pakistan". Anything that
isn't a country (a city, a typo, a company) becomes None: the caller decides whether that is an error or
"unknown", never a guess. Display names are the short ones people use ("United States", "South Korea",
"Turkey"), and they are the values stored in the database.
"""

import unicodedata
from dataclasses import dataclass
from functools import lru_cache

# alpha-2, alpha-3, display name. Source: ISO 3166-1 (249 entries).
_TABLE = """
AF AFG Afghanistan
AX ALA Åland Islands
AL ALB Albania
DZ DZA Algeria
AS ASM American Samoa
AD AND Andorra
AO AGO Angola
AI AIA Anguilla
AQ ATA Antarctica
AG ATG Antigua and Barbuda
AR ARG Argentina
AM ARM Armenia
AW ABW Aruba
AU AUS Australia
AT AUT Austria
AZ AZE Azerbaijan
BS BHS Bahamas
BH BHR Bahrain
BD BGD Bangladesh
BB BRB Barbados
BY BLR Belarus
BE BEL Belgium
BZ BLZ Belize
BJ BEN Benin
BM BMU Bermuda
BT BTN Bhutan
BO BOL Bolivia
BQ BES Caribbean Netherlands
BA BIH Bosnia and Herzegovina
BW BWA Botswana
BV BVT Bouvet Island
BR BRA Brazil
IO IOT British Indian Ocean Territory
BN BRN Brunei
BG BGR Bulgaria
BF BFA Burkina Faso
BI BDI Burundi
CV CPV Cape Verde
KH KHM Cambodia
CM CMR Cameroon
CA CAN Canada
KY CYM Cayman Islands
CF CAF Central African Republic
TD TCD Chad
CL CHL Chile
CN CHN China
CX CXR Christmas Island
CC CCK Cocos (Keeling) Islands
CO COL Colombia
KM COM Comoros
CG COG Republic of the Congo
CD COD Democratic Republic of the Congo
CK COK Cook Islands
CR CRI Costa Rica
CI CIV Ivory Coast
HR HRV Croatia
CU CUB Cuba
CW CUW Curaçao
CY CYP Cyprus
CZ CZE Czech Republic
DK DNK Denmark
DJ DJI Djibouti
DM DMA Dominica
DO DOM Dominican Republic
EC ECU Ecuador
EG EGY Egypt
SV SLV El Salvador
GQ GNQ Equatorial Guinea
ER ERI Eritrea
EE EST Estonia
SZ SWZ Eswatini
ET ETH Ethiopia
FK FLK Falkland Islands
FO FRO Faroe Islands
FJ FJI Fiji
FI FIN Finland
FR FRA France
GF GUF French Guiana
PF PYF French Polynesia
TF ATF French Southern Territories
GA GAB Gabon
GM GMB Gambia
GE GEO Georgia
DE DEU Germany
GH GHA Ghana
GI GIB Gibraltar
GR GRC Greece
GL GRL Greenland
GD GRD Grenada
GP GLP Guadeloupe
GU GUM Guam
GT GTM Guatemala
GG GGY Guernsey
GN GIN Guinea
GW GNB Guinea-Bissau
GY GUY Guyana
HT HTI Haiti
HM HMD Heard Island and McDonald Islands
VA VAT Vatican City
HN HND Honduras
HK HKG Hong Kong
HU HUN Hungary
IS ISL Iceland
IN IND India
ID IDN Indonesia
IR IRN Iran
IQ IRQ Iraq
IE IRL Ireland
IM IMN Isle of Man
IL ISR Israel
IT ITA Italy
JM JAM Jamaica
JP JPN Japan
JE JEY Jersey
JO JOR Jordan
KZ KAZ Kazakhstan
KE KEN Kenya
KI KIR Kiribati
KP PRK North Korea
KR KOR South Korea
KW KWT Kuwait
KG KGZ Kyrgyzstan
LA LAO Laos
LV LVA Latvia
LB LBN Lebanon
LS LSO Lesotho
LR LBR Liberia
LY LBY Libya
LI LIE Liechtenstein
LT LTU Lithuania
LU LUX Luxembourg
MO MAC Macau
MG MDG Madagascar
MW MWI Malawi
MY MYS Malaysia
MV MDV Maldives
ML MLI Mali
MT MLT Malta
MH MHL Marshall Islands
MQ MTQ Martinique
MR MRT Mauritania
MU MUS Mauritius
YT MYT Mayotte
MX MEX Mexico
FM FSM Micronesia
MD MDA Moldova
MC MCO Monaco
MN MNG Mongolia
ME MNE Montenegro
MS MSR Montserrat
MA MAR Morocco
MZ MOZ Mozambique
MM MMR Myanmar
NA NAM Namibia
NR NRU Nauru
NP NPL Nepal
NL NLD Netherlands
NC NCL New Caledonia
NZ NZL New Zealand
NI NIC Nicaragua
NE NER Niger
NG NGA Nigeria
NU NIU Niue
NF NFK Norfolk Island
MK MKD North Macedonia
MP MNP Northern Mariana Islands
NO NOR Norway
OM OMN Oman
PK PAK Pakistan
PW PLW Palau
PS PSE Palestine
PA PAN Panama
PG PNG Papua New Guinea
PY PRY Paraguay
PE PER Peru
PH PHL Philippines
PN PCN Pitcairn Islands
PL POL Poland
PT PRT Portugal
PR PRI Puerto Rico
QA QAT Qatar
RE REU Réunion
RO ROU Romania
RU RUS Russia
RW RWA Rwanda
BL BLM Saint Barthélemy
SH SHN Saint Helena
KN KNA Saint Kitts and Nevis
LC LCA Saint Lucia
MF MAF Saint Martin
PM SPM Saint Pierre and Miquelon
VC VCT Saint Vincent and the Grenadines
WS WSM Samoa
SM SMR San Marino
ST STP São Tomé and Príncipe
SA SAU Saudi Arabia
SN SEN Senegal
RS SRB Serbia
SC SYC Seychelles
SL SLE Sierra Leone
SG SGP Singapore
SX SXM Sint Maarten
SK SVK Slovakia
SI SVN Slovenia
SB SLB Solomon Islands
SO SOM Somalia
ZA ZAF South Africa
GS SGS South Georgia and the South Sandwich Islands
SS SSD South Sudan
ES ESP Spain
LK LKA Sri Lanka
SD SDN Sudan
SR SUR Suriname
SJ SJM Svalbard and Jan Mayen
SE SWE Sweden
CH CHE Switzerland
SY SYR Syria
TW TWN Taiwan
TJ TJK Tajikistan
TZ TZA Tanzania
TH THA Thailand
TL TLS Timor-Leste
TG TGO Togo
TK TKL Tokelau
TO TON Tonga
TT TTO Trinidad and Tobago
TN TUN Tunisia
TR TUR Turkey
TM TKM Turkmenistan
TC TCA Turks and Caicos Islands
TV TUV Tuvalu
UG UGA Uganda
UA UKR Ukraine
AE ARE United Arab Emirates
GB GBR United Kingdom
US USA United States
UM UMI United States Minor Outlying Islands
UY URY Uruguay
UZ UZB Uzbekistan
VU VUT Vanuatu
VE VEN Venezuela
VN VNM Vietnam
VG VGB British Virgin Islands
VI VIR U.S. Virgin Islands
WF WLF Wallis and Futuna
EH ESH Western Sahara
YE YEM Yemen
ZM ZMB Zambia
ZW ZWE Zimbabwe
"""

# Other names people and data sources use. Matched after folding case and accents.
_ALIASES: dict[str, tuple[str, ...]] = {
    "PK": ("islamic republic of pakistan",),
    "US": ("usa", "u.s.", "u.s.a.", "united states of america", "america", "us of a"),
    "GB": ("uk", "u.k.", "great britain", "britain", "england", "scotland", "wales", "northern ireland"),
    "AE": ("uae", "u.a.e.", "emirates", "the emirates"),
    "SA": ("ksa", "kingdom of saudi arabia", "saudi"),
    "KR": ("korea", "republic of korea", "korea, republic of", "korea south"),
    "KP": ("democratic people's republic of korea", "korea, democratic people's republic of"),
    "RU": ("russian federation",),
    "IR": ("islamic republic of iran", "iran, islamic republic of", "persia"),
    "SY": ("syrian arab republic",),
    "VN": ("viet nam",),
    "LA": ("lao people's democratic republic", "lao pdr"),
    "BO": ("plurinational state of bolivia", "bolivia, plurinational state of"),
    "VE": ("bolivarian republic of venezuela", "venezuela, bolivarian republic of"),
    "TZ": ("united republic of tanzania", "tanzania, united republic of"),
    "MD": ("republic of moldova", "moldova, republic of"),
    "TW": ("taiwan, province of china", "republic of china"),
    "HK": ("hong kong sar", "hong kong sar china"),
    "MO": ("macao", "macao sar", "macau sar"),
    "TR": ("türkiye", "turkiye", "republic of türkiye"),
    "CZ": ("czechia",),
    "CI": ("côte d'ivoire", "cote d'ivoire"),
    "CV": ("cabo verde",),
    "SZ": ("swaziland",),
    "MK": ("macedonia", "republic of north macedonia"),
    "MM": ("burma",),
    "CD": ("dr congo", "drc", "congo-kinshasa", "congo, the democratic republic of the"),
    "CG": ("congo", "congo-brazzaville"),
    "PS": ("state of palestine", "palestine, state of", "palestinian territories"),
    "VA": ("holy see", "vatican"),
    "FM": ("micronesia, federated states of", "federated states of micronesia"),
    "BN": ("brunei darussalam",),
    "CW": ("curacao",),
    "RE": ("reunion",),
    "ST": ("sao tome and principe",),
    "BL": ("saint barthelemy",),
    "AX": ("aland islands",),
    "NL": ("the netherlands", "holland"),
    "PH": ("the philippines",),
    "BS": ("the bahamas",),
    "GM": ("the gambia",),
    "TL": ("east timor",),
    "FK": ("falkland islands (malvinas)",),
    "BQ": ("bonaire, sint eustatius and saba",),
    "VG": ("virgin islands, british",),
    "VI": ("virgin islands, u.s.", "us virgin islands"),
    "SH": ("saint helena, ascension and tristan da cunha",),
    "MF": ("saint martin (french part)",),
    "SX": ("sint maarten (dutch part)",),
    "PN": ("pitcairn",),
    "CC": ("cocos islands",),
}


@dataclass(frozen=True)
class Country:
    code: str  # ISO alpha-2
    alpha3: str
    name: str


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(plain.casefold().replace("’", "'").split())


@lru_cache(maxsize=1)
def _data() -> tuple[tuple[Country, ...], dict[str, Country]]:
    countries: list[Country] = []
    lookup: dict[str, Country] = {}
    for line in _TABLE.strip().splitlines():
        a2, a3, name = line.split(" ", 2)
        c = Country(a2, a3, name)
        countries.append(c)
        for key in (a2, a3, name):
            lookup[_fold(key)] = c
    by_code = {c.code: c for c in countries}
    for code, names in _ALIASES.items():
        for alias in names:
            lookup.setdefault(_fold(alias), by_code[code])
    return tuple(sorted(countries, key=lambda c: _fold(c.name))), lookup


def all_countries() -> tuple[Country, ...]:
    """Every country, sorted by display name."""
    return _data()[0]


def lookup(value: str | None) -> Country | None:
    """The country a value names (display name, alias, alpha-2 or alpha-3 code), or None."""
    if not value or not value.strip():
        return None
    table = _data()[1]
    key = _fold(value)
    return table.get(key) or table.get(key.rstrip("."))


def normalize(value: str | None) -> str | None:
    """The display name for a country value, or None when it isn't one."""
    c = lookup(value)
    return c.name if c else None


def by_code(code: str | None) -> Country | None:
    """A country by its ISO alpha-2 code ("UK" is accepted for GB)."""
    if not code:
        return None
    code = code.strip().upper()
    if code == "UK":
        code = "GB"
    return next((c for c in all_countries() if c.code == code), None)


NAMES: frozenset[str] = frozenset(c.name for c in all_countries())
