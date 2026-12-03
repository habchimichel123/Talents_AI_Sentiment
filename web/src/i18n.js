/* Every word on the page, in both languages.
 *
 * One file rather than strings spread through the components, because the
 * failure mode of piecemeal translation is a page that is 90% Arabic with
 * four English labels left in it, and nothing in a build catches that. Here
 * a missing key is visible: the two objects sit side by side, and
 * `checkTranslations` fails the build if they ever diverge.
 *
 * Direction is a property of the language, not a separate setting, so `dir`
 * lives here too and the app has one thing to read.
 *
 * The Arabic is Modern Standard, with the plain register the dashboard uses
 * in English - this is an instrument, not a brochure, and the English copy
 * is deliberately flat. Numbers stay Western digits (٠-٩ are not used in
 * Gulf interfaces as often as people expect, and the charts render Western
 * digits regardless, so mixing them would be worse than picking one).
 */

export const LANGUAGES = {
  en: { code: "en", dir: "ltr", name: "English", other: "ar" },
  ar: { code: "ar", dir: "rtl", name: "العربية", other: "en" },
};

export const DEFAULT_LANG = "en";

const en = {
  // --- shell ---
  title: "AI Mood",
  sub: "How public online conversation feels about AI and superintelligence. Updated in batches, usually about once a day.",
  showing: "Showing",
  switchTo: "العربية",
  seeNumbers: "See the numbers ↓",
  loading: "Loading…",
  showNumbers: "Show numbers",
  hideNumbers: "Hide numbers",
  dismiss: "Dismiss",
  posts: "posts",
  day: "Day",
  "ins.oneInN": (n) => `about 1 in ${n} posts`,
  // --- insight sentences ---
  // Composed prose rather than labels. `points` is signed: the caller passes
  // the already-rounded magnitude and a direction, because "3 points above"
  // and "أعلى بـ ٣ نقاط" put the number in different places.
  "ins.oneIn": (name, oneIn, count) =>
    `${name} in ${oneIn}${count ? ` (${count})` : ""}.`,
  "ins.inLine": (days) => `In line with the last ${days} days.`,
  "ins.vsAverage": (n, dir, days) =>
    `${n} point${n === 1 ? "" : "s"} ${dir === "up" ? "above" : "below"} its ${days}-day average.`,
  "ins.typicalDay": (name) => `A typical day for ${name.toLowerCase()}.`,
  "ins.vsWindowAverage": (n, dir, days) =>
    `${n} point${n === 1 ? "" : "s"} ${dir === "up" ? "above" : "below"} the ${days}-day average.`,
  "ins.highest": "Highest in this window.",
  "ins.lowest": "Lowest in this window.",
  "ins.smallSample": (n) =>
    `Only ${n} posts, so treat the exact figure loosely.`,
  "ins.leadsTypical": (name) =>
    `${name} leads here, as it does across topics generally.`,
  "ins.leadsBy": (name, n, dir) =>
    `${name} leads here, ${n} point${n === 1 ? "" : "s"} ${dir === "up" ? "above" : "below"} the other topics.`,
  "ins.leadsPlain": (name) => `${name} leads here.`,
  "ins.mostOf": (name, total) =>
    `The most ${name.toLowerCase()} topic of the ${total}.`,
  "ins.nthMostOf": (rank, name, total) =>
    `${rank} most ${name.toLowerCase()} of ${total} topics.`,
  "ins.postsAbout": (n, topic) => `${n} posts about ${topic.toLowerCase()}.`,
  "ins.postsOther": (n) => `${n} posts that fit no other topic.`,
  "ins.distinctive": (name, n, dir) =>
    `Most distinctive: ${name.toLowerCase()}, ${n} point${n === 1 ? "" : "s"} ${dir === "up" ? "above" : "below"} the others.`,
  "ins.likeOthers": "Reads much like the other sources.",
  "ins.stanceLeads": (name, share) => `${name} — ${share}%`,
  "ins.observingMeans":
    "Most posts discuss AI without saying whether the author uses it.",
  "ins.usingRatio": (x) =>
    `Of those who say, ${x}x as many use it as avoid it.`,
  "ins.avoidingMore": "Of those who say, more avoid it than use it.",
  "ins.mentions": (n) => `${n} mentions in this period.`,
  "ins.noBaseline":
    "No comparable earlier period yet, so this is a count, not a rise.",
  "ins.brandNew": "Did not appear at all in the previous period.",
  "ins.timesPrevious": (x, prev) => `${x}x the previous period (${prev}).`,
  "ins.downFrom": (prev) => `Down from ${prev} in the previous period.`,
  "ins.levelWith": (prev) => `About level with the previous period (${prev}).`,
  "ins.aboveAverage": (pct, days) => `${pct}% above the ${days}-day average.`,
  "ins.belowAverage": (pct, days) => `${pct}% below the ${days}-day average.`,
  "ins.typicalLookups": "A typical day for look-ups.",
  "ins.attentionCaveat":
    "Attention, not approval: this counts people who looked, not what they felt.",
  "hero.leads": (share, n) => `leads at ${share} of ${n} posts`,
  "hero.intensity": (v) => ` · average intensity ${v}/5`,
  "hero.intensityShort": (v) => `average intensity ${v}/5`,
  sample: "Sample",

  // --- tracks ---
  "track.all": "All AI talk",
  "track.ai": "AI generally",
  "track.si": "Superintelligence / AGI",

  // --- live strip ---
  updatedAgo: (ago) => `Updated ${ago}`,
  checking: "Checking for data…",
  latestHour: (when) => `latest data hour ${when}`,
  newData: "new data",
  "fresh.fresh": "up to date",
  "fresh.late": "an update looks late",
  "fresh.stale": "not updating",
  "fresh.unknown": "age unknown",
  justNow: "just now",
  minutesAgo: (n) => `${n} minute${n === 1 ? "" : "s"} ago`,
  hoursAgo: (n) => `${n} hour${n === 1 ? "" : "s"} ago`,
  daysAgo: (n) => `${n} day${n === 1 ? "" : "s"} ago`,

  // --- hero ---
  "hero.readsMostly": "the conversation reads mostly",
  "hero.rightNow": "Right now",
  "hero.mostRecently": "Most recently",
  "hero.notEnough":
    "Not enough posts yet to say how the conversation reads. The canvas stays blank until there are.",
  "hero.reading": "Reading the last day of posts…",
  "hero.paintedLive": "Painted live",
  "hero.painted": "Painted",
  "hero.note": (where) =>
    `from ${where}: every stroke takes its colour from one post's emotion, so the colours on screen are the mix itself, and paint falls faster when more people are posting.`,
  "hero.staleNote":
    " The last 24 hours are still being processed, so this is the most recent day with a full sample.",
  "hero.blankNote":
    "Each stroke takes its colour from one post's emotion, so the canvas is the mix rather than a picture of it. It paints once there are posts to paint from.",
  "hero.last24": "the last 24 hours",

  // --- panels ---
  "panel.now": "Mood right now",
  "panel.now.note": (n) =>
    `Emotion mix of posts from the last 24 hours. Sample: ${n} posts.`,
  "panel.series": "Mood over time",
  "panel.series.note":
    "Each emotion's share of daily posts, over the last 30 days. Every panel uses the same scale, so they can be compared with each other.",
  "panel.topics": "Mood by topic",
  "panel.topics.note": (min) =>
    `What people are talking about, and how they feel about each. Last 7 days. Topics with fewer than ${min} posts are omitted.`,
  "panel.stance": "Using it, or avoiding it",
  "panel.stance.note":
    "What people say about their own relationship with AI, by day. Days with too few posts are left as gaps rather than drawn.",
  "panel.tracks": "AI generally vs superintelligence",
  "panel.tracks.note":
    "The same emotion mix for each track, over the last 7 days. This panel ignores the selector above, since the comparison is the point.",
  "panel.sources": "By platform",
  "panel.sources.note":
    "The same emotions per source, over the last 7 days. These are different audiences, not a sample of one population, so the differences between them are partly differences between the platforms themselves.",
  "panel.words": "Rising words and emojis",
  "panel.words.note": (days) =>
    `Most prominent terms over the last ${days} days, against the ${days} days before. Drawn from each hour's top terms, so this ranks what stood out, not every word used.`,
  "panel.attention": "Attention: who is looking it up",
  "panel.attention.note":
    "Daily Wikipedia pageviews for AI topics, over the last 30 days. Every other panel measures people who posted; this one measures people who went looking and said nothing.",
  "panel.reality": "Reality check",
  "panel.about": "About this data",

  // --- words panel ---
  words: "Words",
  emojis: "Emojis",
  noWords: "No word appeared often enough to rank yet.",
  noEmojis: "No emoji appeared often enough to rank yet.",
  new: "new",
  "words.noBaseline": (days) =>
    `The archive is not yet ${days} days old, so the previous period is empty and every term below counts as new. Rise and fall starts working once there is that much history — the counts themselves are real now.`,

  // --- reality check ---
  "reality.figure": "Figure",
  "reality.who": "Who was asked",
  "reality.question": "Question",
  "reality.source": "Source",
  "reality.empty":
    "No survey figures have been entered yet. They are added by hand from published reports, with a link to each, so that they can be checked.",

  // --- attention ---
  "attention.which": "Which pages, over this period",
  "attention.empty":
    "No pageview data yet. Wikipedia publishes daily counts about a day behind, so this fills in after the first run that reaches it.",
  pageviews: "Pageviews",

  // --- low sample ---
  lowSample: (count, min, what) =>
    `Not enough data yet to show this honestly — ${count} ${what} in this slice, and the dashboard hides anything under ${min}. It will fill in as collection continues.`,
  notShown: (count, min) =>
    `Not shown — ${count} posts, under the ${min} minimum.`,

  // --- glossary ---
  "gloss.ai": "AI",
  "gloss.ai.body":
    "The technology that exists today: chatbots, image generators, coding assistants, recommendation feeds. Each system is built for particular tasks, however broad the range has become.",
  "gloss.agi": "AGI — artificial general intelligence",
  "gloss.agi.body":
    "A hypothetical system that matches human ability across essentially any cognitive task, rather than being built for specific ones. It does not exist; whether it is close, far off, or incoherent as a goal is exactly what people argue about.",
  "gloss.si": "SI — superintelligence",
  "gloss.si.body":
    "Also hypothetical, and a step beyond AGI: substantially better than the best humans at essentially everything, including improving itself. This is the term most tied to the safety and existential-risk conversation.",
  "gloss.split": "How this dashboard splits them",
  "gloss.split.body":
    "By keyword, nothing cleverer. A post counts as superintelligence if it mentions AGI, superintelligence, AI safety, AI alignment, AI doom or existential risk; everything else matching the AI keyword list counts as AI generally. A post mentioning both counts as superintelligence, since that is the narrower signal. So this measures which conversation someone is having — not which technology actually exists.",

  // --- footer ---
  "footer.collected": "posts collected",
  "footer.last24": "in the last 24h",
  "footer.classified": "classified",
  "footer.falseMatch": "keyword false matches, discarded",
  "footer.sourcesTitle": "Sources and their skews.",
  "footer.sourcesBody":
    "Each platform has a different audience, so their numbers are not interchangeable:",
  "footer.limitsTitle": "Limits.",
  "footer.latest": "Latest data hour:",
  "footer.historyFrom": "history begins",
  "footer.none": "none yet",
};

const ar = {
  title: "مزاج الذكاء الاصطناعي",
  sub: "كيف يشعر الحديث العام على الإنترنت تجاه الذكاء الاصطناعي والذكاء الخارق. يُحدَّث على دفعات، مرة واحدة يوميًا تقريبًا.",
  showing: "العرض",
  switchTo: "English",
  seeNumbers: "اعرض الأرقام ↓",
  loading: "جارٍ التحميل…",
  showNumbers: "اعرض الأرقام",
  hideNumbers: "أخفِ الأرقام",
  dismiss: "إخفاء",
  posts: "منشور",
  day: "اليوم",
  "ins.oneInN": (n) => `نحو منشور من كل ${n}`,
  "ins.oneIn": (name, oneIn, count) =>
    `${name} في ${oneIn}${count ? ` (${count})` : ""}.`,
  "ins.inLine": (days) => `متوافق مع آخر ${days} أيام.`,
  "ins.vsAverage": (n, dir, days) =>
    `${dir === "up" ? "أعلى" : "أدنى"} بـ ${n} نقطة من متوسط ${days} أيام.`,
  "ins.typicalDay": (name) => `يوم معتاد بالنسبة لـ${name}.`,
  "ins.vsWindowAverage": (n, dir, days) =>
    `${dir === "up" ? "أعلى" : "أدنى"} بـ ${n} نقطة من متوسط ${days} أيام.`,
  "ins.highest": "الأعلى في هذه الفترة.",
  "ins.lowest": "الأدنى في هذه الفترة.",
  "ins.smallSample": (n) => `${n} منشور فقط، فتعامل مع الرقم بتحفظ.`,
  "ins.leadsTypical": (name) => `${name} يتصدر هنا، كما يتصدر في المواضيع عمومًا.`,
  "ins.leadsBy": (name, n, dir) =>
    `${name} يتصدر هنا، ${dir === "up" ? "أعلى" : "أدنى"} بـ ${n} نقطة من بقية المواضيع.`,
  "ins.leadsPlain": (name) => `${name} يتصدر هنا.`,
  "ins.mostOf": (name, total) => `أكثر المواضيع ${name} من بين ${total}.`,
  "ins.nthMostOf": (rank, name, total) =>
    `المرتبة ${rank} في ${name} من ${total} مواضيع.`,
  "ins.postsAbout": (n, topic) => `${n} منشور عن ${topic}.`,
  "ins.postsOther": (n) => `${n} منشور لا يندرج تحت موضوع آخر.`,
  "ins.distinctive": (name, n, dir) =>
    `أبرز ما يميزه: ${name}، ${dir === "up" ? "أعلى" : "أدنى"} بـ ${n} نقطة من البقية.`,
  "ins.likeOthers": "يقرأ مثل بقية المصادر إلى حد كبير.",
  "ins.stanceLeads": (name, share) => `${name} — ٪${share}`,
  "ins.observingMeans":
    "معظم المنشورات تناقش الذكاء الاصطناعي دون أن تذكر إن كان كاتبها يستخدمه.",
  "ins.usingRatio": (x) => `ممن ذكروا، من يستخدمه ${x} أضعاف من يتجنبه.`,
  "ins.avoidingMore": "ممن ذكروا، من يتجنبه أكثر ممن يستخدمه.",
  "ins.mentions": (n) => `${n} إشارة في هذه الفترة.`,
  "ins.noBaseline": "لا توجد فترة سابقة قابلة للمقارنة بعد، فهذا عدد لا صعود.",
  "ins.brandNew": "لم يظهر إطلاقًا في الفترة السابقة.",
  "ins.timesPrevious": (x, prev) => `${x} أضعاف الفترة السابقة (${prev}).`,
  "ins.downFrom": (prev) => `انخفض عن ${prev} في الفترة السابقة.`,
  "ins.levelWith": (prev) => `قريب من الفترة السابقة (${prev}).`,
  "ins.aboveAverage": (pct, days) => `أعلى بـ ٪${pct} من متوسط ${days} يومًا.`,
  "ins.belowAverage": (pct, days) => `أدنى بـ ٪${pct} من متوسط ${days} يومًا.`,
  "ins.typicalLookups": "يوم معتاد من عمليات البحث.",
  "ins.attentionCaveat":
    "انتباه لا موافقة: هذا يحصي من بحث، لا ما شعر به.",
  "hero.leads": (share, n) => `يتصدر بنسبة ${share} من ${n} منشور`,
  "hero.intensity": (v) => ` · متوسط الشدة ${v}/٥`,
  "hero.intensityShort": (v) => `متوسط الشدة ${v}/٥`,
  sample: "العينة",

  "track.all": "كل الحديث عن الذكاء الاصطناعي",
  "track.ai": "الذكاء الاصطناعي عمومًا",
  "track.si": "الذكاء الخارق / الذكاء العام",

  updatedAgo: (ago) => `آخر تحديث ${ago}`,
  checking: "جارٍ التحقق من البيانات…",
  latestHour: (when) => `آخر ساعة بيانات ${when}`,
  newData: "بيانات جديدة",
  "fresh.fresh": "محدَّث",
  "fresh.late": "التحديث متأخر",
  "fresh.stale": "لا يتم التحديث",
  "fresh.unknown": "العمر غير معروف",
  justNow: "الآن",
  minutesAgo: (n) => `قبل ${n} دقيقة`,
  hoursAgo: (n) => `قبل ${n} ساعة`,
  daysAgo: (n) => `قبل ${n} يوم`,

  "hero.readsMostly": "الحديث يغلب عليه",
  "hero.rightNow": "الآن",
  "hero.mostRecently": "في آخر قياس",
  "hero.notEnough":
    "لا توجد منشورات كافية بعد لقول كيف يقرأ الحديث. تبقى اللوحة فارغة حتى تتوفر.",
  "hero.reading": "جارٍ قراءة منشورات آخر يوم…",
  "hero.paintedLive": "تُرسم مباشرة",
  "hero.painted": "رُسمت",
  "hero.note": (where) =>
    `من ${where}: كل ضربة فرشاة تأخذ لونها من شعور منشور واحد، فالألوان على الشاشة هي المزيج نفسه، وتتسارع الرسمة كلما زاد عدد المنشورات.`,
  "hero.staleNote":
    " ما زالت آخر ٢٤ ساعة قيد المعالجة، لذا هذا أحدث يوم بعينة كاملة.",
  "hero.blankNote":
    "كل ضربة فرشاة تأخذ لونها من شعور منشور واحد، فاللوحة هي المزيج لا صورة عنه. تبدأ الرسم حين تتوفر منشورات.",
  "hero.last24": "آخر ٢٤ ساعة",

  "panel.now": "المزاج الآن",
  "panel.now.note": (n) =>
    `مزيج المشاعر في منشورات آخر ٢٤ ساعة. العينة: ${n} منشور.`,
  "panel.series": "المزاج عبر الزمن",
  "panel.series.note":
    "حصة كل شعور من المنشورات اليومية خلال آخر ٣٠ يومًا. كل اللوحات تستخدم المقياس نفسه، فيمكن مقارنتها ببعضها.",
  "panel.topics": "المزاج حسب الموضوع",
  "panel.topics.note": (min) =>
    `عمّ يتحدث الناس، وكيف يشعرون تجاه كل موضوع. آخر ٧ أيام. تُحذف المواضيع التي تقل منشوراتها عن ${min}.`,
  "panel.stance": "يستخدمه أم يتجنبه",
  "panel.stance.note":
    "ما يقوله الناس عن علاقتهم هم بالذكاء الاصطناعي، يومًا بيوم. الأيام ذات المنشورات القليلة تُترك فجوات بدل رسمها.",
  "panel.tracks": "الذكاء الاصطناعي عمومًا مقابل الذكاء الخارق",
  "panel.tracks.note":
    "مزيج المشاعر نفسه لكل مسار، خلال آخر ٧ أيام. هذه اللوحة تتجاهل المُحدِّد أعلاه، لأن المقارنة هي المقصد.",
  "panel.sources": "حسب المنصة",
  "panel.sources.note":
    "المشاعر نفسها لكل مصدر، خلال آخر ٧ أيام. هذه جماهير مختلفة لا عينة من مجتمع واحد، لذا الفروق بينها هي جزئيًا فروق بين المنصات نفسها.",
  "panel.words": "كلمات ورموز صاعدة",
  "panel.words.note": (days) =>
    `أبرز المصطلحات خلال آخر ${days} أيام، مقابل الـ${days} أيام التي سبقتها. مأخوذة من أبرز مصطلحات كل ساعة، فهي ترتيب لما برز لا لكل كلمة استُخدمت.`,
  "panel.attention": "الانتباه: من يبحث عنه",
  "panel.attention.note":
    "مشاهدات ويكيبيديا اليومية لمواضيع الذكاء الاصطناعي خلال آخر ٣٠ يومًا. كل اللوحات الأخرى تقيس من كتب؛ هذه تقيس من بحث ولم يقل شيئًا.",
  "panel.reality": "مراجعة الواقع",
  "panel.about": "عن هذه البيانات",

  words: "الكلمات",
  emojis: "الرموز",
  noWords: "لم تتكرر أي كلمة بما يكفي للترتيب بعد.",
  noEmojis: "لم يتكرر أي رمز بما يكفي للترتيب بعد.",
  new: "جديد",
  "words.noBaseline": (days) =>
    `لم يبلغ الأرشيف ${days} يومًا بعد، فالفترة السابقة فارغة وكل مصطلح أدناه يُحتسب جديدًا. يبدأ الصعود والهبوط بالعمل حين يتوفر هذا القدر من التاريخ — أما الأعداد نفسها فحقيقية الآن.`,

  "reality.figure": "النسبة",
  "reality.who": "من سُئل",
  "reality.question": "السؤال",
  "reality.source": "المصدر",
  "reality.empty":
    "لم تُدخل أي أرقام استطلاعات بعد. تُضاف يدويًا من تقارير منشورة، مع رابط لكل منها، حتى يمكن التحقق منها.",

  "attention.which": "أي الصفحات، خلال هذه الفترة",
  "attention.empty":
    "لا توجد بيانات مشاهدات بعد. تنشر ويكيبيديا الأعداد اليومية بتأخير يوم تقريبًا، فتظهر بعد أول تشغيل يصل إليها.",
  pageviews: "المشاهدات",

  lowSample: (count, min, what) =>
    `لا توجد بيانات كافية لعرض هذا بأمانة — ${count} ${what} في هذه الشريحة، واللوحة تخفي ما يقل عن ${min}. ستمتلئ مع استمرار الجمع.`,
  notShown: (count, min) => `غير معروض — ${count} منشور، أقل من الحد ${min}.`,

  "gloss.ai": "الذكاء الاصطناعي",
  "gloss.ai.body":
    "التقنية الموجودة اليوم: روبوتات المحادثة، ومولدات الصور، ومساعدات البرمجة، وخلاصات التوصيات. كل نظام مبني لمهام بعينها، مهما اتسع نطاقها.",
  "gloss.agi": "الذكاء العام الاصطناعي",
  "gloss.agi.body":
    "نظام افتراضي يضاهي قدرة الإنسان في أي مهمة ذهنية تقريبًا، بدل أن يكون مبنيًا لمهام محددة. غير موجود؛ وهل هو قريب أم بعيد أم هدف غير متماسك أصلًا، فهذا بالضبط ما يختلف الناس حوله.",
  "gloss.si": "الذكاء الخارق",
  "gloss.si.body":
    "افتراضي أيضًا، وخطوة أبعد من الذكاء العام: أفضل بكثير من أمهر البشر في كل شيء تقريبًا، بما في ذلك تطوير نفسه. وهو المصطلح الأوثق صلة بحديث السلامة والخطر الوجودي.",
  "gloss.split": "كيف تفصل بينها هذه اللوحة",
  "gloss.split.body":
    "بالكلمات المفتاحية، لا أكثر. يُحتسب المنشور ضمن الذكاء الخارق إذا ذكر الذكاء العام أو الذكاء الخارق أو سلامة الذكاء الاصطناعي أو مخاطره أو الخطر الوجودي؛ وكل ما عداه مما يطابق قائمة الكلمات يُحتسب ضمن الذكاء الاصطناعي عمومًا. والمنشور الذي يذكر الاثنين يُحتسب ضمن الذكاء الخارق لأنه الإشارة الأضيق. فهذا يقيس أي حديث يخوضه الشخص، لا أي تقنية موجودة فعلًا.",

  "footer.collected": "منشور مجموع",
  "footer.last24": "في آخر ٢٤ ساعة",
  "footer.classified": "مصنَّف",
  "footer.falseMatch": "مطابقات خاطئة للكلمات، مستبعدة",
  "footer.sourcesTitle": "المصادر وانحيازاتها.",
  "footer.sourcesBody":
    "لكل منصة جمهور مختلف، فأرقامها ليست قابلة للتبادل:",
  "footer.limitsTitle": "الحدود.",
  "footer.latest": "آخر ساعة بيانات:",
  "footer.historyFrom": "يبدأ التاريخ في",
  "footer.none": "لا شيء بعد",
};

/* Taxonomy labels. Separate from the copy above because these are the names
   of stored values, not sentences: the keys here must match common/config.py
   exactly, and a mismatch shows as a raw snake_case value on the chart. */
export const LABELS = {
  en: {
    emotion: {
      fear: "Fear",
      excitement: "Excitement",
      trust: "Trust",
      anger: "Anger",
      resignation: "Resignation",
      humor: "Humor",
      neutral: "Neutral",
      disgust: "Disgust",
      existential_threat: "Existential threat",
    },
    pulse: {
      excitement: "Excitement",
      anxiety: "Anxiety",
      disgust: "Disgust",
      existential_threat: "Existential threat",
      indifference: "Indifference",
    },
    stance: {
      using: "Using it",
      avoiding: "Avoiding it",
      forced: "Forced to use it",
      observing: "Just watching",
    },
    topic: {
      jobs: "Jobs",
      money: "Money",
      creativity: "Creativity",
      education: "Education",
      relationships: "Relationships",
      safety_si: "Safety / superintelligence",
      privacy: "Privacy",
      productivity: "Productivity",
      other: "Other",
    },
    topicShort: {
      safety_si: "Safety / SI",
      relationships: "Relations",
      productivity: "Productivity",
    },
    language: { all: "All languages", en: "English", ar: "Arabic" },
  },
  ar: {
    emotion: {
      fear: "خوف",
      excitement: "حماس",
      trust: "ثقة",
      anger: "غضب",
      resignation: "استسلام",
      humor: "سخرية",
      neutral: "حياد",
      disgust: "اشمئزاز",
      existential_threat: "تهديد وجودي",
    },
    pulse: {
      excitement: "حماس",
      anxiety: "قلق",
      disgust: "اشمئزاز",
      existential_threat: "التهديد الوجودي",
      indifference: "اللامبالاة",
    },
    stance: {
      using: "يستخدمه",
      avoiding: "يتجنبه",
      forced: "مضطر لاستخدامه",
      observing: "يراقب فقط",
    },
    topic: {
      jobs: "الوظائف",
      money: "المال",
      creativity: "الإبداع",
      education: "التعليم",
      relationships: "العلاقات",
      safety_si: "السلامة / الذكاء الخارق",
      privacy: "الخصوصية",
      productivity: "الإنتاجية",
      other: "أخرى",
    },
    topicShort: {
      safety_si: "السلامة",
      relationships: "العلاقات",
      productivity: "الإنتاجية",
    },
    language: { all: "كل اللغات", en: "الإنجليزية", ar: "العربية" },
  },
};

export function makeLabels(lang) {
  const table = LABELS[lang] ?? LABELS[DEFAULT_LANG];
  const fallback = LABELS[DEFAULT_LANG];
  return function label(kind, key) {
    return table[kind]?.[key] ?? fallback[kind]?.[key] ?? key;
  };
}

export const STRINGS = { en, ar };

/* Which keys are missing or extra, in either direction.
 *
 * Returned rather than thrown so the build check can report all of them at
 * once; a translation gap found one key per run is a long afternoon.
 */
export function checkTranslations() {
  const problems = [];
  const enKeys = new Set(Object.keys(en));
  const arKeys = new Set(Object.keys(ar));
  for (const k of enKeys) if (!arKeys.has(k)) problems.push(`ar missing: ${k}`);
  for (const k of arKeys) if (!enKeys.has(k)) problems.push(`en missing: ${k}`);
  // A key whose English is a function and whose Arabic is a bare string
  // renders as "[object Object]" or crashes on call.
  for (const k of enKeys) {
    if (arKeys.has(k) && typeof en[k] !== typeof ar[k]) {
      problems.push(`type differs: ${k} (${typeof en[k]} vs ${typeof ar[k]})`);
    }
  }
  return problems;
}

/* Look a string up. Falls back to English, then to the key itself, because a
   visible key is a bug report and a blank space is not. */
export function makeT(lang) {
  const table = STRINGS[lang] ?? STRINGS[DEFAULT_LANG];
  return function t(key, ...args) {
    const value = table[key] ?? STRINGS[DEFAULT_LANG][key] ?? key;
    return typeof value === "function" ? value(...args) : value;
  };
}
