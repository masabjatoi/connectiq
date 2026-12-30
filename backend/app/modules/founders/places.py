"""Research segments by place: Pakistan, England, the rest of the UK, everywhere else.

A connection's place is where they live. For someone found outside the network it is where their company is based,
because that is what public pages say, and the pages label it so.

LinkedIn gives "United Kingdom" and a town, never the nation, so England is recognised from the town. A UK founder
whose town is missing or isn't on these lists is "UK, nation not known": never assumed to be English.
"""

from typing import Any

from sqlalchemy import case, func

PAKISTAN, UK = "Pakistan", "United Kingdom"
SEGMENTS: tuple[tuple[str, str], ...] = (
    ("pakistan", "Pakistan"),
    ("england", "England"),
    ("uk_other", "Rest of the UK"),
    ("uk_unknown", "UK, nation not known"),
    ("international", "Other countries"),
    ("unknown", "Country not known"),
)

ENGLAND = frozenset(
    x.strip()
    for x in """
    england, london, greater london, city of london, westminster, camden, islington, hackney, croydon, ealing,
    harrow, wembley, ilford, romford, bromley, kingston upon thames, richmond, twickenham, hounslow, uxbridge,
    enfield, barnet, stratford, walthamstow, wimbledon, manchester, greater manchester, salford, stockport, bolton,
    bury, oldham, rochdale, wigan, trafford, altrincham, birmingham, solihull, wolverhampton, walsall, dudley,
    west bromwich, coventry, warwick, leamington spa, royal leamington spa, rugby, cambridge, peterborough,
    huntingdon, ely, oxford, banbury, bicester, abingdon, bristol, bath, gloucester, cheltenham, swindon, exeter,
    plymouth, torquay, taunton, bruton, yeovil, truro, falmouth, bournemouth, poole, southampton, portsmouth,
    winchester, basingstoke, reading, slough, windsor, maidenhead, bracknell, newbury, high wycombe, aylesbury,
    milton keynes, guildford, woking, crawley, brighton, hove, brighton and hove, eastbourne, hastings, worthing,
    maidstone, canterbury, dartford, ashford, tunbridge wells, royal tunbridge wells, chelmsford, colchester,
    southend-on-sea, basildon, harlow, watford, st albans, stevenage, hemel hempstead, welwyn garden city, luton,
    bedford, northampton, kettering, leicester, loughborough, nottingham, derby, lincoln, mansfield, stoke-on-trent,
    newcastle-under-lyme, stafford, burton upon trent, tamworth, telford, shrewsbury, worcester, hereford, liverpool,
    birkenhead, wirral, warrington, chester, crewe, preston, blackpool, blackburn, burnley, lancaster, leeds,
    bradford, sheffield, huddersfield, wakefield, halifax, doncaster, rotherham, barnsley, york, harrogate, hull,
    kingston upon hull, scunthorpe, grimsby, middlesbrough, darlington, durham, sunderland, newcastle upon tyne,
    gateshead, carlisle, norwich, ipswich, bury st edmunds, great yarmouth, kings lynn, king's lynn, salisbury
    """.replace("\n", " ").split(",")
)
OTHER_NATIONS = frozenset(
    x.strip()
    for x in """
    scotland, glasgow, edinburgh, aberdeen, dundee, inverness, stirling, perth, paisley, falkirk, livingston,
    st andrews, ayr, kilmarnock, dunfermline, wales, cardiff, swansea, newport, wrexham, bangor, aberystwyth,
    barry, llanelli, merthyr tydfil, northern ireland, belfast, derry, londonderry, lisburn, newry, craigavon
    """.replace("\n", " ").split(",")
)


def segment(country: str | None, city: str | None) -> str:
    if not country:
        return "unknown"
    if country == PAKISTAN:
        return "pakistan"
    if country != UK:
        return "international"
    town = (city or "").strip().casefold()
    return "england" if town in ENGLAND else "uk_other" if town in OTHER_NATIONS else "uk_unknown"


def segment_sql(country: Any, city: Any) -> Any:
    """The same rule in SQL. `test_founders` checks the two agree."""
    town = func.lower(func.btrim(func.coalesce(city, "")))
    return case(
        (country.is_(None), "unknown"),
        (country == PAKISTAN, "pakistan"),
        (country != UK, "international"),
        (town.in_(sorted(ENGLAND)), "england"),
        (town.in_(sorted(OTHER_NATIONS)), "uk_other"),
        else_="uk_unknown",
    )
