# SUMETECH™ EduLink V5

Mfumo kamili wa shule wenye backend (Python/Flask) na database (SQLite).
Una login za majukumu manne: **Admin**, **Mwalimu**, **Mzazi**, **Mwanafunzi** —
pamoja na upatikanaji kwa **simu za kizamani kupitia USSD**.

## Vipengele

### Msingi
- Uthibitishaji (login/logout) kwa majukumu manne, password zimehifadhiwa kwa usalama (hashed)
- **Admin**: muhtasari wa shule, kuongeza watumiaji, kusimamia ada
- **Mwalimu**: kuona madarasa yake, kuweka mahudhurio, kuingiza alama
- **Mzazi**: kuona mahudhurio, alama, na hali ya ada ya watoto wake
- **Mwanafunzi**: kuona mahudhurio, alama na ada yake mwenyewe
- **Ujumbe**: mazungumzo binafsi kati ya watumiaji wowote (mwalimu ↔ mzazi, n.k.)

### Vipengele vya V5 (vipya)
1. **Digital Report Card** — ripoti ya alama inayoweza kuchapishwa/ku-save kama PDF, ikiwa na nafasi ya mwanafunzi darasani (`/students/<id>/report/<term>`)
2. **Ratiba ya shule (Timetable)** — kwa darasa/somo/mwalimu/muda, admin anaweza kuongeza vipindi
3. **Utafutaji wa haraka** wa mwanafunzi kwa jina au namba ya usajili (`/search`)
4. **Smart Dashboard** — asilimia ya mahudhurio ya leo, na orodha ya "wanafunzi wanaohitaji uangalizi" (mahudhurio hafifu au alama za chini)
5. **Notifications** — matangazo ya shule (tofauti na ujumbe binafsi), yenye lengo la watazamaji (wote/walimu/wazazi/wanafunzi)
6. **Student Profile** kamili — ukurasa mmoja wenye kila kitu kuhusu mwanafunzi (`/students/<id>`)
7. **Audit log** — historia ya nani-amefanya-nini (login, kuongeza mtumiaji, malipo, mahudhurio, alama, matangazo)
8. **Backup** — admin anaweza kupakua nakala ya database wakati wowote (`/admin/backup`)
9. **USSD** (`ussd.py` + `/ussd`) — wazazi wenye simu za kizamani wanaweza kupiga *384*XX# kuona mahudhurio, matokeo, na ada — **bila intaneti**

## Jinsi ya kuendesha (kwenye kompyuta yako)

```bash
cd edulink
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
python database.py            # tengeneza database + data ya majaribio
python app.py                 # anzisha server
```

Fungua kivinjari kwenye **http://localhost:5000**

## Akaunti za majaribio (demo)

| Jukumu           | Username        | Password      | Simu (kwa USSD) |
|------------------|------------------|---------------|-------------------|
| SUMETECH Admin (wewe) | `admin`     | `Admin@2026`  | —                 |
| Mkuu wa Shule    | `mkuu.shule`     | `Shule@123`   | —                 |
| Mwalimu          | `j.mollel`       | `Teach@123`   | —                 |
| Mzazi            | `p.mwakalinga`   | `Parent@123`  | `0712345001`      |
| Mwanafunzi       | `s.mwakalinga`   | `Student@123` | —                 |

**Mkuu wa Shule** ana uwezo sawa na SUMETECH Admin isipokuwa kuongeza akaunti mpya za mfumo (hilo limebaki kwako pekee, mwenye mfumo).

## USSD — jinsi inavyofanya kazi

`ussd.py` ina mantiki nzima ya menyu (mahudhurio / matokeo / ada), na inatambua
mzazi kwa **namba yake ya simu** (bila password — hii ndiyo kawaida kwa USSD).

**Kujaribu bila gateway halisi (kwenye kompyuta yako):**
```bash
python ussd.py
```
Itakuuliza namba ya simu (jaribu `0712345001`) kisha ikuruhusu kupitia menyu kama mtu halisi kwenye simu.

**Kuiweka kwenye USSD halisi (*384*XX#) — vitu vinavyohitajika:**
1. Akaunti na aggregator (Africa's Talking, Beem Africa, au moja kwa moja na Vodacom/Airtel/Tigo) — hii ina gharama ya kila mwezi
2. Namba fupi (short code) — mfano `*384*88#`
3. App hii iwe imewekwa mahali penye URL ya umma (HTTPS) — si kwenye kompyuta yako binafsi
4. Uelekeze "USSD callback URL" ya aggregator kwenda `https://yourdomain.tld/ussd`

Bila hatua hizo 4, USSD haiwezi kufanya kazi kwenye simu halisi — huu ni ukweli wa kiufundi wa jinsi mitandao ya simu inavyofanya kazi, si kikwazo cha msimbo huu.

## Muundo wa mradi

```
edulink/
├── app.py              # Flask app — routes zote (wavuti + USSD)
├── ussd.py             # Mantiki ya menyu ya USSD (feature phones)
├── database.py         # Muunganisho wa database + data ya majaribio + audit log helper
├── schema.sql           # Muundo wa jedwali (users, students, attendance, grades, fees,
│                         #   messages, timetable, notifications, audit_log)
├── requirements.txt
├── static/
│   ├── style.css
│   └── logo.png
└── templates/           # Kurasa za HTML (Jinja2) — dashboards, report card, timetable,
                          #   notifications, search, audit log, n.k.
```

## Kabla ya kuweka mtandaoni (production)

1. Badilisha `app.secret_key` katika `app.py` uwe siri ya kweli (weka kama environment variable)
2. Zima `debug=True` katika `app.run()`
3. Tumia database imara zaidi (PostgreSQL/MySQL) badala ya SQLite ikiwa watumiaji watakuwa wengi
4. Ongeza HTTPS kupitia hosting yako (Render, Railway, PythonAnywhere, VPS n.k.)
5. Ongeza ukurasa wa admin wa "kuongeza mwanafunzi" moja kwa moja (kwa sasa hufanyika kwenye database)
6. Unganisha malipo halisi ya ada (M-Pesa/Airtel Money API) badala ya "record payment" ya mkono
7. Kwa USSD halisi: fuata hatua 4 zilizoelezwa hapo juu (aggregator + short code + hosting)
8. Panga backup za kiotomatiki (mfano: `cron` inayoendesha `/admin/backup` kila usiku)

## AI ya baadaye

Kama ilivyoelezwa kwenye mpango wa awali, AI (kuchambua matokeo, kugundua maeneo
yanayohitaji msaada, kutoa mapendekezo kwa walimu) ni hatua ya mbali zaidi —
inahitaji data ya kutosha ya matokeo halisi kwanza kabla haijawa na maana.
