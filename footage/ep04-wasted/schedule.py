"""After the uploader has put EP04 up as private: thumbnail, AI label, translations, captions, schedule.

    python schedule.py --dry     -> prints what would be set, calls nothing
    python schedule.py           -> sets it all; YouTube makes the video public at PUBLISH_AT

Same auth as ep03's publish.py (the automation repo's token). Unlike publish.py this never sets the
video public itself: it stays private with status.publishAt, so the release does not depend on this
machine being on. PUBLISH_AT targets a global English audience (US midday, UK evening, India late
night), not the channel's existing Nepali-music subscribers.
"""
import json, os, sys

AUTOMATION = "D:/pmst-services/automation"
HERE = os.path.dirname(os.path.abspath(__file__))
EPISODE = os.path.basename(HERE)
DONE = os.path.join(AUTOMATION, "upload_queue", "_uploaded", EPISODE)
CAPTIONS = os.path.join(HERE, "captions", "ep04.en.srt")
PUBLISH_AT = "2026-11-14T17:00:00Z"     # Sat: 12:00 ET, 09:00 PT, 17:00 UK, 22:30 IST, 22:45 NPT

sys.path.insert(0, HERE)
from enqueue import DISCLOSURE          # noqa: E402

NOTE_AUDIO = {"es": "(Audio en inglés, subtítulos disponibles)", "pt": "(Áudio em inglês, legendas disponíveis)",
              "hi": "(ऑडियो अंग्रेज़ी में है, सबटाइटल उपलब्ध हैं)", "fr": "(Audio en anglais, sous-titres disponibles)"}
LOCALIZATIONS = {
    "es": {"title": "¿5 horas al día en tu teléfono? Esto es lo que realmente te cuesta",
           "description": "\n".join([
               "Cinco horas al día en el teléfono parece normal. Le pedí a la IA que hiciera las cuentas, y se quedó en silencio.",
               "76 días al año. En los próximos 40 años, son 8 años. Un tercio de cada día que estás despierto, "
               "perdido de cinco en cinco horas.",
               "Luego me dijo cómo recuperarlo: una hora hoy. Son 15 días al año.",
               "", "¿Cuánto tiempo pasas frente a la pantalla? Escribe tu número en los comentarios.",
               NOTE_AUDIO["es"], "", DISCLOSURE, "", "#Shorts #TiempoDePantalla #Motivación #DesarrolloPersonal"])},
    "pt": {"title": "5 horas por dia no celular? Veja o quanto isso realmente custa",
           "description": "\n".join([
               "Cinco horas por dia no celular parece normal. Pedi para a IA fazer as contas, e ela ficou em silêncio.",
               "76 dias por ano. Nos próximos 40 anos, são 8 anos. Um terço de cada dia em que você está acordado, "
               "perdido de cinco em cinco horas.",
               "Depois ela me disse como recuperar: uma hora hoje. São 15 dias por ano.",
               "", "Qual é o seu tempo de tela? Comente o seu número.",
               NOTE_AUDIO["pt"], "", DISCLOSURE, "", "#Shorts #TempoDeTela #Motivação #DesenvolvimentoPessoal"])},
    "hi": {"title": "रोज़ 5 घंटे फ़ोन पर? जानिए इसकी असली कीमत",
           "description": "\n".join([
               "रोज़ पाँच घंटे फ़ोन पर बिताना आम लगता है। मैंने AI से हिसाब लगाने को कहा, और वह चुप हो गया।",
               "साल में 76 दिन। अगले 40 सालों में, यह 8 साल हैं। जागते हुए हर दिन का एक तिहाई, "
               "पाँच-पाँच घंटे करके खो जाता है।",
               "फिर उसने बताया कि इसे वापस कैसे लें: आज एक घंटा। यानी साल में 15 दिन।",
               "", "आपका स्क्रीन टाइम कितना है? कमेंट में अपना नंबर लिखिए।",
               NOTE_AUDIO["hi"], "", DISCLOSURE, "", "#Shorts #ScreenTime #Motivation #SelfImprovement"])},
    "fr": {"title": "5 heures par jour sur ton téléphone ? Voilà ce que ça coûte vraiment",
           "description": "\n".join([
               "Cinq heures par jour sur son téléphone, ça paraît normal. J'ai demandé à l'IA de faire le calcul, et elle s'est tue.",
               "76 jours par an. Sur les 40 prochaines années, ça fait 8 ans. Un tiers de chaque journée éveillée, "
               "perdu cinq heures à la fois.",
               "Puis elle m'a dit comment les récupérer : une heure aujourd'hui. Ça fait 15 jours par an.",
               "", "C'est quoi ton temps d'écran ? Écris ton chiffre en commentaire.",
               NOTE_AUDIO["fr"], "", DISCLOSURE, "", "#Shorts #TempsDécran #Motivation #DéveloppementPersonnel"])},
}

if __name__ == "__main__":
    dry = "--dry" in sys.argv
    if dry:
        from enqueue import META as meta
    else:
        meta = json.load(open(os.path.join(DONE, "meta.json"), encoding="utf-8"))
    for k, v in LOCALIZATIONS.items():
        assert len(v["title"]) <= 100 and len(v["description"]) <= 5000, k
    snippet = {k: meta[k] for k in ("title", "description", "tags", "categoryId", "defaultLanguage")}
    snippet["defaultAudioLanguage"] = "en"
    status = {"privacyStatus": "private", "publishAt": PUBLISH_AT, "selfDeclaredMadeForKids": meta["madeForKids"],
              "containsSyntheticMedia": True, "embeddable": True, "publicStatsViewable": True, "license": "youtube"}
    if dry:
        print("snippet:", json.dumps(snippet, ensure_ascii=False)[:300], "...")
        print("status:", status)
        for k, v in LOCALIZATIONS.items():
            print(f"{k}: {v['title']}  ({len(v['title'])} chars)")
        print("captions:", CAPTIONS, os.path.getsize(CAPTIONS), "bytes")
        sys.exit(0)

    sys.path.insert(0, AUTOMATION); os.chdir(AUTOMATION)
    from main import YouTubePlaylistManager                # noqa: E402
    from googleapiclient.http import MediaFileUpload       # noqa: E402
    res_path = os.path.join(DONE, "result.json")
    res = json.load(open(res_path)); vid = res["videoId"]
    m = YouTubePlaylistManager(); m.authenticate(); yt = m.youtube

    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(os.path.join(DONE, "thumbnail.jpg"),
                                                                mimetype="image/jpeg")).execute()
    print("thumbnail set")
    r = yt.videos().update(part="snippet,status,localizations", body={
        "id": vid, "snippet": snippet, "status": status, "localizations": LOCALIZATIONS}).execute()
    print("status:", r["status"]); print("localizations:", sorted(r.get("localizations", {})))
    yt.captions().insert(part="snippet", body={"snippet": {"videoId": vid, "language": "en", "name": "English",
                                                           "isDraft": False}},
                         media_body=MediaFileUpload(CAPTIONS, mimetype="application/octet-stream")).execute()
    print("captions: English uploaded")
    res.update(privacyStatus="private (scheduled)", publishAt=PUBLISH_AT, thumbnail="thumbnail.jpg (custom)",
               containsSyntheticMedia=r["status"].get("containsSyntheticMedia"), localizations=sorted(LOCALIZATIONS))
    json.dump(res, open(res_path, "w"), indent=2)
    print(f"scheduled: {res['url']} goes public {PUBLISH_AT}")
