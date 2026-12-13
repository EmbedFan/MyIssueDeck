A MyIssueDeck egy helyi hibakövető emberek és MI-alapú programozó ügynökök számára. Ez az oldal az irányítópultot mutatja be. A tartalomjegyzékből egy témára ugorhat; a böngésző keresője (Ctrl+F) ezen az oldalon szavakat keres.

## Első lépések {#start}

- **Jelentkezzen be** hozzáférési tokennel a bejelentkezési oldalon. A tokeneket a Beállítások oldalon hozhatja létre (lásd: [Beállítások](#settings)).
- A **bal oldali panel** az aktuális projekt nézeteit (Áttekintés, Kanban, Lista, Keresés), az *Új elem* gombot, a Beállításokat, a projektek listáját és legalul ezt a Súgót tartalmazza.
- A **felső sávban** van a keresőmező (nyomja meg a `/` billentyűt), az élő frissítések kapcsolatjelzője, a **nyelvlista** és a Beállítások hivatkozás.
- Az alapértelmezett nyelvet és a világos vagy sötét témát a Beállítások oldalon adhatja meg; a nyelvet bárki bármikor átállíthatja a nyelvlistával.

## Projektek {#projects}

- A projekt önálló nyilvántartás saját fajtákkal, állapotokkal, ágakkal és kiegészítő mezőkkel. Projektet a bal oldali panel alján lévő *Projektek* listában válthat.
- Az **Új projekt** sablonból hoz létre projektet (alap, ügynök-munkafolyamat, szoftvercsapat). Projekt pillanatképből is létrehozható (lásd: [Importálás és exportálás](#import-export)).
- Az Áttekintésen a **Pillanatkép exportálása** az egész projektet ZIP-fájlként tölti le. A **Projekt törlése** a projekt kulcsának begépelését kéri; előbb biztonsági pillanatkép készül, és a törlést megtagadja, amíg ügynöki munkamenet aktív.

## Elemek, fajták és állapotok {#items}

- Az elemnek azonosítója (például `FEAT-0001`), fajtája (funkció, hiba, feladat, probléma ... a projekt szerint), állapota, címe, **Markdown** formátumú tartalma, címkéi, kiegészítő mezői, hivatkozásai, kapcsolatai és tevékenységi naplója van.
- Elemet az *Új elem* gombbal (billentyű: `n`) hozhat létre. Az űrlap előnézetet mutat a Markdownról. Az elemet megnyitva szerkesztheti, megjegyzést fűzhet hozzá, és láthatja a munkameneteit.
- Az **állapotok** az ötlettől a kész elemig viszik az elemet (például Javasolt, Folyamatban, Blokkolva, Kiadásra kész, Kész). A kiadást igénylő állapotot, általában a *Kész*-et az elem **kiadásával** éri el: rögzítik az ágat és a verziót (például egy commitot). Az ügynökök ezt az API-n vagy az MCP-n (`ship_item`) keresztül teszik.
- **Idő:** a *Becsült idő* és az *Eltöltött idő* órában van megadva, és az Áttekintésen összegződik.
- A **kapcsolatok** elemeket kötnek össze: *blokkolja* / *blokkolja őt*, és *kapcsolódik*.
- A törölt elem csak el van rejtve, és visszaállítható.

## Kanban tábla {#board}

- Minden oszlop egy állapot. **Húzzon egy kártyát** másik oszlopba az állapot módosításához. Üzenet erősíti meg a módosítást; ha elutasítják, a kártya visszakerül.
- A tábla újratöltés nélkül követi mások és az MI-ügynökök módosításait. A húzás alatt álló kártyát soha nem cseréli le.
- A tábla fölötti, választható *Aktív ügynöki munkamenetek* kisalkalmazást a Beállításokban kapcsolhatja be.

## Lista, keresés és szűrők {#list-search}

- A **Lista** táblázatban mutatja az elemeket. A szűrőkhöz nyomja meg az `f` billentyűt (állapot, fajta, címke, kiegészítő mezők). A szűrők projektenként menthetők.
- A **Keresés** szavakat keres a címekben és a tartalomban. A `/` billentyű a keresőmezőre ugrik.
- Az **Összetett keresés** (a Keresés oldal gombja) blokkokból épít keresést: szavak vagy reguláris kifejezés, fajták és állapotok, ÉS/VAGY kapcsolattal és csoportokkal. Az ÉS erősebben köt, mint a VAGY; ezen csoporttal lehet változtatni. A szavak töve alapján keres (az `import` megtalálja az `importing`-ot), és minden szónak szerepelnie kell. A *Dokumentum* blokk azokat az elemeket találja meg, amelyekhez van egyező, hozzákapcsolt dokumentum (a szavakat úgy keresi, ahogy le vannak írva, tővezetés nélkül; megadható a dokumentum fajtája is). A túl lassú reguláris kifejezést leállítja, és az oldal jelzi, hogy az eredmény hiányos. A keresés a címben van, ezért könyvjelzőzhető. Az utolsó keresést minden projekthez megőrzi, és a Keresés oldal megnyitásakor visszatér; a párbeszédablakban egy keresést névvel is elmenthet, a mentett kereséseket futtathatja, átnevezheti és törölheti. A mentett keresések a projekt pillanatképének és GitHub-exportjának részei.
- A **Dokumentumok** oldal Markdown-dokumentumokat tárol: promptokat, leírásokat, kéréseket, jelentéseket és útmutatókat (felhasználói útmutató, használati leírás, MCP-szolgáltatás leírása). Mindegyiknek van 1 és 10000 közötti prioritása (új útmutatónál 30, egyébként 100), amely szerkesztéskor módosítható. A lista a kisebb számokat mutatja elöl; a *Rendezés prioritás szerint* jelölő törlésével a dokumentum azonosítója szerint rendez.
- A listán több elemet kijelölve egy lépésben módosíthatja az állapotukat, címkéiket vagy ágaikat, illetve törölheti vagy visszaállíthatja őket.

## Áttekintés, idő és diagramok {#overview}

- Az Áttekintés állapotonkénti számlálókat, az összes becsült és eltöltött időt, állapotdiagramot, a becsült és eltöltött időt összehasonlító diagramot, a legutóbbi elemeket, és ha be van kapcsolva, az aktív ügynöki munkameneteket mutatja.

## MI-ügynökök, munkamenetek és élő frissítések {#agents}

- Az ügynök egy elemen **munkamenetet** indít céllal, haladási megjegyzéseket fűz hozzá, és összegzéssel lezárja. A munkamenetek az Áttekintésen, az elemen és a tábla kisalkalmazásában láthatók.
- **Élő frissítések:** a megnyitott oldalak követik a máshol végzett módosításokat. A felső sávi jelző mutatja, hogy az oldal naprakész-e. A szerkesztés alatt álló űrlapot soha nem írja felül; helyette értesítés kínálja a módosítást. A működést a Beállításokban adhatja meg. Részletek: [Élő frissítések](#live-updates).

## Élő frissítések {#live-updates}

A megnyitott oldalak újratöltés nélkül követik az ügynökök, az API, az importok vagy egy másik böngészőlap által végzett módosításokat.

- **Működés:** az oldal kapcsolatot tart a kiszolgálóval. Ha valami változik, a kiszolgáló jelzi, és az oldal frissíti a megváltozott részt; a módosított bejegyzések néhány másodpercig ki vannak emelve. Ha a kapcsolat nem lehetséges vagy megszakad, az oldal helyette meghatározott időközönként frissíti magát, a böngésző pedig magától újracsatlakozik.
- **A jelző** a felső sávban *Kapcsolódás...*, *Élő* vagy *Nincs kapcsolat: időszakos frissítés* állapotot mutat. Ráhúzva a szöveg is megjelenik.
- **A szerkesztés biztonságos:** a szerkesztés alatt álló űrlapot soha nem írja felül. Alapértelmezés szerint értesítés kínálja a módosítást; beállítható, hogy a módosítás csak a mentés után lépjen életbe.

Hol állítható: **Beállítások**, **Élő frissítés** szakasz. Az **E beállítások visszaállítása az alapértelmezettre** gomb a táblázat szerinti állapotot állítja vissza.

| Beállítás | Értékek | Alapérték | Mit csinál |
| --- | --- | --- | --- |
| A változások élő követése | be / ki | be | A főkapcsoló. Kikapcsolva egy oldal sem követi a változásokat; újratöltés kell hozzájuk. |
| Az élő frissítést követő nézetek | Kanban tábla, Lista, Áttekintés, Elemoldal (egyenként be / ki) | mind be | Csak a bekapcsolt nézetek frissülnek maguktól. |
| Követett események | Elemek változásai, Munkamenetek, Tevékenységi bejegyzések (egyenként be / ki) | mind be | Csak ezek a változásfajták okoznak frissítést. |
| Tartalék frissítési időköz | 5–300 másodperc | 30 | Milyen gyakran frissül az oldal, ha az élő kapcsolat nem érhető el. |
| A módosított bejegyzések kiemelése | 0–30 másodperc (0 = nincs kiemelés) | 3 | Meddig marad megjelölve a módosított bejegyzés. |
| Ha a szerkesztett nézet megváltozik | Értesítés megjelenítése / Alkalmazás mentés után | Értesítés megjelenítése | *Értesítés megjelenítése*: üzenet kínálja a módosítást, a beírt szöveg változatlan marad. *Alkalmazás mentés után*: a módosítás a mentés után lép életbe. |
| A kapcsolat jelzőjének megjelenítése | be / ki | be | Megjeleníti vagy elrejti a jelzőt a felső sávban. |

Példa: lassú hálózaton állítsa a tartalék időközt 120 másodpercre; ha csak a táblán akarja követni az ügynök munkáját, kapcsolja ki a *Kanban tábla* kivételével az összes nézetet.

## Beállítások {#settings}

- **Megjelenés:** színek a világos és a sötét témához, alapszínekre való visszaállítással.
- **Megjelenítés** és **Követési alapértékek:** az alapértelmezett nyelv és téma, valamint az új elemek alapértelmezett becsült ideje.
- **Ügynöki munkamenetek kisalkalmazás** és **Élő frissítések:** mi látszik, és hogyan követik az oldalak a módosításokat.
- **Navigáció:** mely importeszközök (*GitHub-import*, *Importtörténet*, *Fájlimport*) jelenjenek meg a bal oldali panelen. Alapértelmezés szerint ki vannak kapcsolva; az oldalak továbbra is elérhetők a címükön.
- **GitHub-exportok:** a tároló, az ág, a mappa és a tokent tartalmazó környezeti változó neve (lásd: [Importálás és exportálás](#import-export)).
- **Projekt:** a projekt neve és leírása.
- **Hozzáférési tokenek:** tokenek létrehozása, átnevezése, hatókörük (`read`, `agent`, `admin`) módosítása, újragenerálása és törlése; a kiszolgáló konfigurációjának tokenjei is megjeleníthetők és újragenerálhatók. Token újragenerálása után frissítse az azt használó összes klienst.
- **Naplózás:** a beállítások minden módosítása, titkos értékek nélkül.

## Importálás és exportálás {#import-export}

- A **Fájlimport** CSV, JSON és Markdown feladatlistákat olvas be. A **GitHub-import** egy GitHub-tároló hibáit importálja. Az **Importtörténet** a korábbi importokat sorolja fel. Ez a három menüpont akkor látszik a bal oldali panelen, ha a Beállításokban be van kapcsolva.
- **Pillanatképek:** a *Pillanatkép exportálása* ZIP-fájlt ír. A *Pillanatkép importálása* pontos előnézet után projektet hoz létre pillanatképből, vagy frissít egyet; a mindkét helyen meglévő elemeknél kiválaszthatja, hogy a projekt változata marad, a pillanatképé lép életbe ha újabb, vagy mindig a pillanatképé. A projektből soha nem törlődik semmi.
- **GitHub-tároló:** a *GitHub* oldal egy projektet egyszerű fájlokként exportál egy tárolóba, exportonként egy committal, és onnan vissza is importál. Előbb hozzon létre egy privát tárolót, és a tartalmához olvasási és írási joggal rendelkező tokent tegyen a Beállításokban megadott környezeti változóba (alapértelmezés: `GITHUB_PAT`). Az oldal munka közben minden lépést megmutat, és nem töltődik újra. A tárolóban lévő projektek listája már ott van, amikor megnyitja az importrészt: a kiszolgáló a háttérben naprakészen tartja (alapértelmezés szerint 60 percenként, a Beállításokban állítható; a fájlokat csak akkor olvassa újra, ha a tároló megváltozott), a *A lista frissítése most* pedig azonnal újraolvassa. Ugyanígy az exportrész is már mutatja, mit változtatna egy export a kiválasztott projektnél, és frissen tartja az ellenőrzést (csak az ellenőrzést, exportot soha; az *Ellenőrzés most újra* azonnal megismétli).
- Ugyanezek a funkciók a parancssorban is megvannak: `issuedeck export-audit-bundle`, `import-audit-bundle`, `github-test`, `github-list`, `github-export`, `github-import`.

## A MyIssueDeck frissítése {#updating}

A **telepített példány** (a telepítő által készített, `install.json` fájlt tartalmazó mappa) a vezérlőpultból új kiadást kereshet és telepíthet. **Soha nem frissít magától.** Fejlesztői példánynak, Dockeres vagy pip-es telepítésnek soha nem ajánl frissítést.

- **Keresés:** induláskor, majd néhány óránként (és a Beállítások > Frissítések oldalon az **Ellenőrzés most** gombra) a kiszolgáló beolvassa a tárhely legújabb kiadását a GitHubról. Csak olvas. A hálózat hiánya nem hiba: az eredmény a Beállításokban látható.
- **A verziódoboz** a bal panel tetején a verziót mutatja; ráhúzva látszik, mikor volt az utolsó ellenőrzés és mit talált.
- **Új kiadást** akkor ajánl, ha a telepítőfájlok csatolva vannak a kiadáshoz. A rendszergazdák ilyenkor szalagot látnak **Frissítés** gombbal (és **Kiadási jegyzet**, illetve az adott verzióra **Elvetés** lehetőséggel).
- **Frissítés most:** megerősítés után a telepítő letöltődik, miközben a régi verzió fut, ellenőrzi az SHA-256 ellenőrző összeget, biztonsági mentés készül az adatokról és a konfigurációról, majd az új verzió települ és elindul. Ha bármi hibázik, a régi verzió áll vissza. A régebbi verzióra való visszatérés kézi lépés; a mentések a Beállításokban láthatók.

Hol állítható: **Beállítások**, **Frissítések** szakasz.

| Beállítás | Értékek | Alapérték | Mit csinál |
| --- | --- | --- | --- |
| Tárhely | `tulajdonos/név` | `EmbedFan/MyIssueDeck` | Innen olvassa a kiadásokat. |
| Automatikus ellenőrzés | be / ki | be | Kikapcsolva csak az **Ellenőrzés most** gombra ellenőriz. |
| Ellenőrzések közötti órák | 1–168 | 24 | Milyen gyakran fut az automatikus ellenőrzés. |
| Token változó | egy környezeti változó neve, vagy üres | üres | Csak privát tárhely kiadásainak olvasásához kell. Maga a token sosem jelenik meg és nem itt tárolódik. |
| A telepítő könyvtárai | Csak akkor tölti le, ha a telepítőben nincsenek / Mindig letölti / Soha nem tölti le | Csak akkor tölti le, ha a telepítőben nincsenek | Letölti-e a telepítő a könyvtárakat a csomagindexből. Olyan Pythonhoz kell, amelyet a telepítőcsomag nem fed le. |
| A telepítő környezete | `NÉV=érték` sorok | üres | A telepítőnek átadott változók, például ha a Windows alkalmazásvezérlés blokkol egy natív könyvtárat. Csak a `PIP_*`, `UV_*`, `DISABLE_SQLALCHEMY_CEXT*`, proxy- és tanúsítványváltozók engedélyezettek. |

## Billentyűparancsok {#shortcuts}

A billentyűparancsok akkor működnek, ha a fókusz nem szövegmezőben van. Az **F1** mindenhol működik.

| Billentyű | Művelet |
| --- | --- |
| `F1` | Megnyitja ezt a súgót saját lapon (a második lenyomás ugyanazt a lapot használja); a böngésző saját súgója nem nyílik meg |
| `/` | A keresőre ugrik |
| `n` | Új elem az aktuális projektben |
| `f` | A lista szűrőinek megjelenítése vagy elrejtése |
| `j` / `k` | Következő / előző elem |
| `g`, majd `h` | Az áttekintésre ugrik |
| `g`, majd `l` | A listára ugrik |
| `g`, majd `k` | A Kanban táblára ugrik |
| `g`, majd `s` | A keresőoldalra ugrik |

## MI-ügynök csatlakoztatása {#mcp}

- Az MI-ügynök a MyIssueDeck-kel az **MCP-kiszolgálón** keresztül dolgozik: `python -m issuedeck.mcp` az `ISSUEDECK_BASE_URL` (például `http://127.0.0.1:8766`) és az `ISSUEDECK_TOKEN` (`agent` hatókörű token) környezeti változókkal.
- Vegye fel az ügynök konfigurációjába (például `.mcp.json`) `issuedeck` nevű stdio-kiszolgálóként, indítsa újra az ügynököt, és ellenőrizze, hogy megjelennek-e az eszközök.
- Jó rutin: keresse meg a projektet, hozza létre vagy keresse meg az elemet, indítson munkamenetet, rögzítse a haladást és az eltöltött időt, és adja ki az elemet, ha kész.
- A kiszolgálónak futnia kell. A részleteket a `docs` mappa tartalmazza (MCP Client Setup, Agent Work Sessions).
- Lépésenkénti útmutatók, mindegyikhez egy prompt, amely megtanítja az ügynöknek, hogyan dolgozzon ezzel a nyilvántartóval: [Claude](#claude) és [Codex](#codex).

## A MyIssueDeck használata Claude-dal {#claude}

A Claude Code (a parancssor és a szerkesztőbővítmények) és a Claude Desktop az MCP-kiszolgálón keresztül tud dolgozni ezzel a nyilvántartóval. Ez a rész megmutatja, hogyan kell őket összekötni, milyen eszközöket kapnak, hogyan kell a Claude-nak dolgoznia, és ad egy promptot, amely megtanítja neki a munkamódszert.

### A Claude összekötése {#claude-connect}

- Mielőtt hozzákezd: a kiszolgáló fut, és van `agent` hatókörű tokenje (Beállítások). Ezzel a hatókörrel a Claude olvashatja és írhatja az elemeket, de nem tud belépni az irányítópultra. Kell még az MCP-kiszolgálót elindító parancs: a telepített példánynál `<telepítési mappa>\.venv\Scripts\python.exe -m issuedeck.mcp`, a forráskönyvtárnál `uv --directory <mappa> run python -m issuedeck.mcp`.
- Claude Code: a projekt mappájában futtassa ezt: `claude mcp add --env ISSUEDECK_BASE_URL=http://127.0.0.1:8765 --env ISSUEDECK_TOKEN=<az-On-tokenje> --transport stdio issuedeck -- <a fenti parancs>`. A `--transport stdio` maradjon az utolsó `--env` és a név között, különben a nevet változónak olvassa. A `--scope project` a kiszolgálót a `.mcp.json` fájlba írja, amelyet a verziókezelő megoszt: a tokent ne írja ide, hanem írja ezt: `"ISSUEDECK_TOKEN": "${ISSUEDECK_TOKEN}"`, és állítsa be a változót a környezetében. A `--scope user` minden projektjében elérhetővé teszi a kiszolgálót.
- Ellenőrzés: a `claude mcp list` működő kiszolgálónál `Connected` állapotot mutat, ugyanezt mutatja a `/mcp` a Claude Codeban. A `.mcp.json` kiszolgálója először a jóváhagyására vár: futtassa a `claude` parancsot a mappában, és hagyja jóvá. Ha az eszközök nem jelennek meg, indítson új Claude Code munkamenetet.
- Claude Desktop: nyissa meg a Settings, Developer, Edit Config pontot. A fájl a `claude_desktop_config.json` (Windows: `%APPDATA%\Claude`, macOS: `~/Library/Application Support/Claude`, Linux: `~/.config/Claude`). Vegye fel a kiszolgálót az `mcpServers` alá `command`, `args` és `env` mezőkkel, mentse, majd lépjen ki teljesen a Claude Desktopból, és indítsa újra. Példa a `docs/mcp-clients.md` fájlban van.
- Hová kerül a tanító prompt: a Claude Code minden munkamenet elején beolvassa a projekt mappájában lévő `CLAUDE.md` fájlt (a `~/.claude/CLAUDE.md` minden projektre vonatkozik, a `CLAUDE.local.md` csak Önre). Legyen rövid, legfeljebb nagyjából 200 sor. A Claude Desktopnak nincs ilyen fájlja: illessze be a promptot a beszélgetés elején.
- Ezek a lépések az eszközök dokumentációját követik, 2026-11-27-én ellenőrizve. Az eszközök változnak: ha egy parancsot elutasít, nézze meg az eszköz saját dokumentációját.

### Mit tud a Claude {#claude-tools}

A Claude 32 eszközt kap az MCP-kiszolgálótól:

| Csoport | Eszközök |
|---|---|
| Projektek | `list_projects`, `get_project_config` |
| Elemek | `create_item`, `get_item`, `update_item`, `bulk_update_items`, `delete_item`, `list_items`, `search_items`, `append_item_event`, `ship_item` |
| Kapcsolatok | `add_relationship`, `remove_relationship` |
| Munkamenetek | `start_work_session`, `update_work_session`, `finish_work_session`, `get_work_session`, `list_work_sessions` |
| Képek (SVG) | `upload_image`, `upload_image_data`, `list_images`, `get_image`, `delete_image` |
| Dokumentumok (Markdown) | `create_document`, `get_document`, `list_documents`, `update_document`, `delete_document`, `list_document_revisions`, `link_document`, `unlink_document`, `list_item_documents` |

### Hogyan dolgozzon a Claude {#claude-method}

A Claude kövesse az elem életciklusát, hogy a tábla és az elem oldala mindig a valós állapotot mutassa:

1. Indítás: `start_work_session` céllal, majd az elem legyen `in_progress`.
2. Közben: `update_work_session` minden fontos lépésnél. Ha Önre kell várnia, az elem legyen `blocked`, és írja le az okot.
3. Minden szakasz végén: `finish_work_session` összefoglalóval, majd az elemen frissítse az összes `time_spent` értéket, és az elem szövegének végére írjon haladási jegyzetet.
4. Az utolsó szakasz végén: az elem legyen `ready_to_ship`.
5. Miután a változás be van commitolva és kiadva: `ship_item`; az elem `done` lesz.

Továbbá: létrehozás előtt nézzen körül, minden új elemen adja meg az `estimated_time` értéket, a megemlített elemeket kapcsolja össze (related), és soha ne hagyjon aktív munkamenetet (a be nem fejezett munkamenet tovább látszik a tábla moduljában).

### Példa prompt a Claude-hoz {#claude-prompt}

Másolja ezt a szöveget a projektje `CLAUDE.md` fájljába (vagy illessze be a beszélgetés elején), és a `<project-key>` helyére írja a projektje kulcsát. Bármilyen nyelven működik, amelyen a Claude-dal beszél. Ugyanez a szöveg a `docs/agent-prompts/claude-prompt.md` fájlban is megvan.

```text
# MyIssueDeck: how you track work in this project

The issue tracker of this project is MyIssueDeck. You reach it through the MCP server "issuedeck".
My project key is <project-key>.

## First steps
1. Call list_projects, then get_project_config for <project-key>. Use only the kinds, statuses and tags it lists.
2. If the issuedeck tools are missing, or a call fails with 401 (token) or 404 (project key), or my project key above is still the text <project-key>, stop and tell me. Do not work around it.
3. The life cycle below names the statuses proposed, in_progress, blocked, ready_to_ship and done. If the project has no status with one of these names, use the closest one it lists and tell me which.

## Finding and creating items
- Look before you create: search_items and list_items (filters: kind, status, tag). Do not create duplicates.
- create_item: pick a kind from the project config, write a short title, put the requirement in the body, and always set the custom field estimated_time (hours).
- When I mention another item, link it with add_relationship (related_to).
- Never rewrite text I wrote. Add to it with append_body in update_item.

## The life cycle of an item you work on
The status changes at the moment the event happens, never afterwards.
1. Start (of the item and of every phase): start_work_session (goal = what this phase does), then update_item with status in_progress.
2. During: update_work_session for decisions, defects found and test results. If you must wait for me: update_item with status blocked and append why to the body; set in_progress again when it is solved.
3. End of every phase: finish_work_session with a summary (what was done, the tests, what you did not verify); then update_item with the custom field time_spent (total hours so far) and a progress note appended to the body. Never leave a session active when you stop.
4. End of the last phase: update_item with status ready_to_ship and a note of what is left to check.
5. After the change is committed and released: ship_item (branch, version, commit ids). The status becomes done.

## Documents and images
- Prompts, requests and reports are kept as documents: create_document, get_document, list_documents, update_document, delete_document, list_document_revisions.
- Link every document you create to the item it belongs to: give local_id to create_document, or use link_document. list_item_documents shows the links of an item, unlink_document removes one.
- To change a document: get_document first, then update_document with the revision you read. On a conflict, read it again and merge; never overwrite another person's change. To add a line, use update_document with append_body.
- SVG diagrams are kept with upload_image, list_images, get_image and delete_image. Show an image in an item text with ![name](image:IMG-0001).

## Never, unless I ask you
- Commit, tag, push, or change configuration, tokens or other projects' items.
- Delete items, documents or images.
- Put a token or any other secret into an item, a document or a message.
```

### Ha nem működik {#claude-problems}

- Hiányoznak az eszközök: a `claude mcp list` az `issuedeck` kiszolgálót csatlakozottnak kell mutassa. Ellenőrizze a parancs útvonalát és hogy a kiszolgáló fut-e, és indítson új Claude Code munkamenetet (Claude Desktop: lépjen ki teljesen, és indítsa újra).
- A hívás 401-gyel hibázik: a token rossz, vagy nincs `agent` hatóköre. 404 esetén a projektkulcs rossz.
- A dokumentum módosítása ütközéssel hibázik: közben valaki módosította; olvassa be újra, és egyesítse.

## A MyIssueDeck használata Codexszel {#codex}

A Codex (a parancssori kliens és az IDE-bővítmény) ugyanazon az MCP-kiszolgálón keresztül tud dolgozni ezzel a nyilvántartóval. A kiszolgálót maga a Codex indítja el, kis programként a számítógépén, és az a futó MyIssueDeckkel beszél. Hogy hogyan kell elindítani, azt a Codex a konfigurációs fájljából olvassa, az állandó utasításokat pedig az `AGENTS.md` fájlból.

### A Codex összekötése {#codex-connect}

Ezeket a lépéseket ebben a sorrendben végezze el.

1. **Indítsa el a MyIssueDecket**, és jegyezze meg a címét, például `http://127.0.0.1:8765`. Az MCP-kiszolgáló csak futó kiszolgálóval tud beszélni.
2. **Szerezzen tokent.** Nyissa meg a Beállításokat, hozzon létre egy `agent` hatókörű hozzáférési tokent, és másolja ki. Ezzel a hatókörrel a Codex olvashatja és írhatja az elemeket, de nem tud bejelentkezni az irányítópultra; `admin` nem kell.
3. **Tegye a tokent egy `ISSUEDECK_TOKEN` nevű környezeti változóba**, hogy ne kelljen fájlba írni. Windowson, PowerShellben: `setx ISSUEDECK_TOKEN "<az-On-tokenje>"`. macOS-en vagy Linuxon írja be az `export ISSUEDECK_TOKEN="<az-On-tokenje>"` sort a shell profiljába. A változót csak a később indított programok látják: lépjen ki teljesen a Codexből, és nyisson új terminált, mielőtt újra elindítja.
4. **Vegye fel a kiszolgálót a Codex konfigurációs fájljába.** A fájl a `config.toml` a Codex saját mappájában: `~/.codex/config.toml`, Windowson `C:\Users\<Ön>\.codex\config.toml`. Írja bele ezt (a `command` útvonalát igazítsa a telepítéséhez; forráskönyvtárból futtatva lásd lejjebb):

   ```toml
   [mcp_servers.issuedeck]
   # Az MCP-kiszolgálót futtató program: a MyIssueDeck telepítés Pythonja.
   # Windows: <telepítési mappa>\.venv\Scripts\python.exe   macOS/Linux: <telepítési mappa>/.venv/bin/python
   command = 'C:\Utility\MyIssueDeck\.venv\Scripts\python.exe'
   args = ["-m", "issuedeck.mcp"]
   # A Codex ezt a változót a környezetéből adja tovább a kiszolgálónak; az érték nincs itt tárolva.
   env_vars = ["ISSUEDECK_TOKEN"]

   [mcp_servers.issuedeck.env]
   # A futó MyIssueDeck címe, az 1. lépésből.
   ISSUEDECK_BASE_URL = "http://127.0.0.1:8765"
   ```

   Soha ne írjon ide `url = "http://.../mcp"` sort. A MyIssueDecknek nincs webcíme az MCP-hez: a kiszolgáló helyi program, ezért a bejegyzésben `command` és `args` kell. Az `url` bejegyzés zavaros 401-es vagy 403-as hibával elbukik. Forráskönyvtárból futtatva használja a `command = "uv"` és `args = ["--directory", "<mappa>", "run", "python", "-m", "issuedeck.mcp"]` sorokat. A bejegyzést a Codexszel is megíratheti: `codex mcp add issuedeck --env ISSUEDECK_BASE_URL=http://127.0.0.1:8765 -- <parancs és argumentumok>`.
5. **Indítsa újra a Codexet, és ellenőrizze.** A `codex mcp list` listájában szerepelnie kell az `issuedeck` kiszolgálónak, a `/mcp` a terminálfelületen pedig felsorolja az eszközeit. Az IDE-bővítményben a fájl mentése után indítsa újra a bővítményt. Az eszközök a munkamenet indulásakor töltődnek be, ezért egy már megnyitott munkamenet nem kapja meg őket: indítson újat.
6. **Tanítsa meg a Codexet dolgozni.** Másolja az alábbi promptot a projektje `AGENTS.md` fájljába, és írja be a projektkulcsot. A promptban szereplő név (`issuedeck`) egyezzen a `[mcp_servers.issuedeck]` nevével; ha más nevet választott, mindkét helyen írja át.

Jó tudni:

- A Codex jóváhagyást kérhet, mielőtt egy eszközt meghív. Ennek beállítása (`default_tools_approval_mode`, egy eszközre `tools.<eszköz>.approval_mode`) a Codex dokumentációjában van leírva.
- Az `AGENTS.md` lehet a `~/.codex` mappában (minden projektre) vagy egy projektben; a projektben a Codex a projekt gyökerétől az aktuális mappáig olvassa a fájlokat, mappánként egyet, a közelebbieket később. Az együttes méret korlátozott, alapértelmezés szerint 32 KiB.
- Egy megbízott projektnek saját `.codex/config.toml` fájlja is lehet.
- Ezek a lépések a Codex dokumentációját követik, 2026-11-27-én ellenőrizve. Ha egy parancsot vagy kulcsot elutasít, nézze meg a saját Codex-verziója dokumentációját.

### Mit tud a Codex {#codex-tools}

A Codex ugyanazt a 32 eszközt kapja, mint a Claude: lásd [Mit tud a Claude](#claude-tools). Ugyanazt a munkamódszert követi.

### Példa prompt a Codexhez {#codex-prompt}

Másolja ezt a szöveget a projektje `AGENTS.md` fájljába (vagy illessze be a munkamenet elején), és a `<project-key>` helyére írja a projektje kulcsát. A kulcsot a projekt címében találja az irányítópulton (`/dashboard/<kulcs>`), vagy a `list_projects` eszköz válaszában. Bármilyen nyelven működik, amelyen a Codexszel beszél. Ugyanez a szöveg a `docs/agent-prompts/codex-prompt.md` fájlban is megvan.

```text
# MyIssueDeck: how you track work in this project

The issue tracker of this project is MyIssueDeck. You reach it through the MCP server "issuedeck".
My project key is <project-key>.

## First steps
1. Call list_projects, then get_project_config for <project-key>. Use only the kinds, statuses and tags it lists.
2. If the issuedeck tools are missing, or a call fails with 401 (token) or 404 (project key), or my project key above is still the text <project-key>, stop and tell me. Do not work around it.
3. The life cycle below names the statuses proposed, in_progress, blocked, ready_to_ship and done. If the project has no status with one of these names, use the closest one it lists and tell me which.
4. If a tool call waits for my approval, wait. If I refuse it, do not try the same call again; tell me what you needed.

## Finding and creating items
- Look before you create: search_items and list_items (filters: kind, status, tag). Do not create duplicates.
- create_item: pick a kind from the project config, write a short title, put the requirement in the body, and always set the custom field estimated_time (hours).
- When I mention another item, link it with add_relationship (related_to).
- Never rewrite text I wrote. Add to it with append_body in update_item.

## The life cycle of an item you work on
The status changes at the moment the event happens, never afterwards.
1. Start (of the item and of every phase): start_work_session (goal = what this phase does), then update_item with status in_progress.
2. During: update_work_session for decisions, defects found and test results. If you must wait for me: update_item with status blocked and append why to the body; set in_progress again when it is solved.
3. End of every phase: finish_work_session with a summary (what was done, the tests, what you did not verify); then update_item with the custom field time_spent (total hours so far) and a progress note appended to the body. Never leave a session active when you stop.
4. End of the last phase: update_item with status ready_to_ship and a note of what is left to check.
5. After the change is committed and released: ship_item (branch, version, commit ids). The status becomes done.

## Documents and images
- Prompts, requests and reports are kept as documents: create_document, get_document, list_documents, update_document, delete_document, list_document_revisions.
- Link every document you create to the item it belongs to: give local_id to create_document, or use link_document. list_item_documents shows the links of an item, unlink_document removes one.
- To change a document: get_document first, then update_document with the revision you read. On a conflict, read it again and merge; never overwrite another person's change. To add a line, use update_document with append_body.
- SVG diagrams are kept with upload_image, list_images, get_image and delete_image. Show an image in an item text with ![name](image:IMG-0001).

## Never, unless I ask you
- Commit, tag, push, or change configuration, tokens or other projects' items.
- Delete items, documents or images.
- Put a token or any other secret into an item, a document or a message.
```

### Ha nem működik {#codex-problems}

| Amit lát | Szokásos ok és teendő |
| --- | --- |
| Egy munkamenetből hiányoznak az eszközök, pedig a `codex mcp list` mutatja az `issuedeck` kiszolgálót | A munkamenet a konfiguráció mentése vagy a tokenváltozó beállítása előtt indult. Indítson új munkamenetet; ha a változót épp most állította be, lépjen ki teljesen a Codexből. |
| A `/mcp` állapota `failed`, `0 tools`, vagy `Auth: Unsupported` | A bejegyzés `url`-t használ `command` helyett, vagy a program nem indul. Használja a 4. lépés bejegyzését, és ellenőrizze a `command` útvonalát. |
| A hívás 401-gyel hibázik | Az `ISSUEDECK_TOKEN` nincs beállítva ott, ahol a Codex indult, vagy a token rossz, esetleg újragenerálták. Állítsa be újra, és indítsa újra a Codexet. |
| A hívás 403-mal hibázik | A tokennek nincs `agent` hatóköre. Változtassa meg a hatóköreit a Beállításokban, vagy hozzon létre újat. |
| A hívás 404-gyel hibázik | A projektkulcs rossz. Nézze meg a kulcsot az irányítópult címében, vagy hívja meg a `list_projects` eszközt. |
| A Codex szerint a projektkulcs még mindig `<project-key>` | Írja be a kulcsot az `AGENTS.md` fájlba, a 6. lépés szerint. |
| Egy hívás vár | A Codex az eszköz használata előtt rákérdez; hagyja jóvá, vagy változtassa meg a jóváhagyási beállítást a konfigurációban. |

A kiszolgáló kézi kipróbálásához, beállított változóval, futtassa egy terminálban: `curl -s -H "Authorization: Bearer $ISSUEDECK_TOKEN" http://127.0.0.1:8765/api/v1/projects`. Fel kell sorolnia a projektjeit (PowerShellben `curl.exe` és `$env:ISSUEDECK_TOKEN` kell).

## Hibaelhárítás {#troubleshooting}

- **Nem tud bejelentkezni:** használjon `admin` hatókörű tokent; a tokent egy működő munkamenet Beállítások oldalán vagy a kiszolgáló konfigurációjában ellenőrizheti.
- **Egy oldal nem frissül magától:** nézze meg a kapcsolatjelzőt; az élő frissítések a Beállításokban kikapcsolhatók.
- **A GitHub-export sikertelen:** az üzenet megnevezi az okot (nincs beállítva a tokenváltozó, a tokennek nincs írási joga, nyilvános tároló, közben megváltozott az ág, korlát). Használja a Beállítások *Kapcsolat tesztelése* gombját.
- **További dokumentáció:** a szoftver `docs` mappája, valamint a `README`.
