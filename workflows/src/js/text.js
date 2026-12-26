// Разбор слов клиента. Модель может ошибиться, поэтому каждое число и согласие сверяются с текстом.
const read = (text) => {
  const low = text.toLowerCase().replace(/ё/g, 'е').replace(/(\d)[ \u00a0](?=\d{3}(?!\d))/g, '$1')  // «1 200» — одно число
    .replace(/(^|\s)\+\s*(?=\d)/g, '$1плюс ');
  const words = low.match(/[а-яa-z]+|\d+/g) ?? [];
  const has = (...stems) => words.some((w) => stems.some((s) => w.startsWith(s)));

  const FORMS = [[1, /^(один|одного|одно|одна|одну|одной|одному)$/], [2, /^(два|две|двух|двум|двое|двоих|двоим|пара|пару)$/],
    [3, /^(три|трех|трем|трое|троих|троим)$/], [4, /^(четыре|четырех|четырем|четверо|четверых|четверым)$/],
    [5, /^(пять|пяти|пятеро|пятерых|пятерым)$/], [6, /^(шесть|шести|шестеро|шестерых|шестерым)$/],
    [7, /^(семь|семи|семеро|семерых|семерым)$/], [8, /^(восемь|восьми|восьмеро|восьмерых|восьмерым)$/],
    [9, /^(девять|девяти)$/], [10, /^(десять|десяти|десяток|десятка)$/], [11, /^одиннадцат[ьи]$/], [12, /^двенадцат[ьи]$/],
    [13, /^тринадцат[ьи]$/], [14, /^четырнадцат[ьи]$/], [15, /^пятнадцат[ьи]$/], [16, /^шестнадцат[ьи]$/],
    [17, /^семнадцат[ьи]$/], [18, /^восемнадцат[ьи]$/], [19, /^девятнадцат[ьи]$/], [20, /^двадцат[ьи]$/], [30, /^тридцат[ьи]$/],
    [40, /^сорока?$/], [50, /^пят(ьдесят|идесяти)$/], [60, /^шест(ьдесят|идесяти)$/], [70, /^сем(ьдесят|идесяти)$/],
    [80, /^вос(емьдесят|ьмидесяти)$/], [90, /^девяност[оа]$/], [100, /^ст[оа]$/], [200, /^дв(ести|ухсот)$/],
    [300, /^тр(иста|ехсот)$/], [400, /^четыре(ста|хсот)$/], [500, /^пят(ьсот|исот)$/]];
  const size = (n) => (n >= 100 ? 100 : n >= 20 ? 10 : 1);
  // Соседние числительные складываются: «двадцать пять» — это 25.
  // part — часть фразы: от знака препинания или союза до следующего. «Пожалуйста» с запятыми фразу не делит.
  const tokens = [];
  let part = 0;
  for (const w of low.replace(/[,\s]*пожалуйста[,\s]*/g, ' пожалуйста ').match(/[а-яa-z]+|\d+|[.,;:!?()—–]/g) ?? []) {
    if (/^([^а-яa-z\d]|и|а|но)$/.test(w)) part++;
    if (/^[^а-яa-z\d]$/.test(w)) continue;
    const n = /^\d+$/.test(w) ? Number(w) : FORMS.find(([, rx]) => rx.test(w))?.[0];
    const last = tokens.at(-1);
    if (n === undefined) tokens.push({ word: w, part });
    else if (last?.spelled && !/^\d/.test(w) && size(n) < size(last.last)) { last.n += n; last.last = n; }
    else tokens.push({ n, last: n, part, spelled: !/^\d/.test(w) });
  }
  // Сроки в месяцах. Число, занятое сроком, числом мест уже не считается.
  // «2027 год», «уже 2 года», «в этом месяце» — не срок продления.
  const months = new Set();
  const named = new Set();  // сроки, названные прямо: «на год», «за полгода»; их можно брать и без модели
  const PAST = ['уже', 'этого', 'этом', 'прошлый', 'прошлого'];
  tokens.forEach((t, i) => {
    const w = t.word ?? '';
    const before = [tokens[i - 1], tokens[i - 2]].find((x) => x?.n !== undefined);
    const near = tokens[i - 1]?.n !== undefined || /^(года|лет)$/.test(w) ? before : undefined;
    const add = (m, start) => {
      if (PAST.includes(tokens[start - 1]?.word)) return;
      months.add(m);
      if (['на', 'за', 'срок', 'сроком'].includes(tokens[start - 1]?.word) || tokens.length <= 3) named.add(m);
    };
    const term = (unit, bare) => {
      if (near && unit === 12 && near.n >= 1900) { near.term = true; near.year = true; return; }
      if (near) { near.term = true; add(near.n * unit, tokens.indexOf(near)); } else if (bare) add(bare, i);
    };
    if (w === 'месяце') return;
    if (/^мес(?!т)/.test(w)) term(1, /^(месяцев|месяца)$/.test(w) ? 0 : 1);
    else if (/^квартал/.test(w)) term(3, 3);
    else if (/^(полгод|полугод)/.test(w)) add(6, i);
    else if (/^(год|года|лет|годик|годов\S*)$/.test(w)) {
      const prev = tokens[i - 1]?.word;
      if (/^полтор|^полутор/.test(prev ?? '')) add(18, i - 1);
      else if (prev === 'пол') add(6, i - 1);
      else term(12, /^(года|лет)$/.test(w) ? 0 : 12);
    } else if (/^двухлет/.test(w)) add(24, i);
    else if (/^трехлет/.test(w)) add(36, i);
  });
  const numbers = tokens.filter((t) => t.n !== undefined);
  const spoken = (n) => numbers.some((t) => t.n === n);
  const seatsSaid = (n) => numbers.some((t) => t.n === n && !t.term);

  // Число мест и срок: ответ модели принимаем, только если клиент это написал. Пропустила модель —
  // берём из текста, но лишь когда вариант один: «30 человек», «на год».
  const PEOPLE = /^(мест|человек|сотрудник|лиценз|пользовател)/;
  const people = tokens.filter((t, i) => t.n > 0 && !t.term && PEOPLE.test(tokens[i + 1]?.word ?? ''));
  const oneNumber = people.length === 1 && numbers.filter((t) => !t.term).length === 1 && !has('был', 'вместо', 'сейчас');
  const ground = (slots) => ({
    seats: slots.seats > 0 && seatsSaid(slots.seats) ? slots.seats : oneNumber ? people[0].n : null,
    months: slots.months !== null && months.has(slots.months) ? slots.months : months.size === 1 && named.size === 1 ? [...named][0] : null,
  });

  // Итог, прибавка или убыль.
  // Прибавка: слово роста в одной части фразы с числом — «добавьте к подписке 5», «5 мест добавьте», «выросли на 5».
  // Итог: ближе к числу стоит прямая примета («теперь», «до», «оставьте») или вокруг только обычные слова продления.
  // Вопрос: слово роста стоит отдельно от числа, число относится к незнакомому глаголу («наняли 5 человек»)
  // или при росте итог вышел бы не больше нынешнего.
  const TOTAL = ['станет', 'стало', 'будет', 'всего', 'теперь', 'нас', 'итого', 'до', 'остав', 'остал', 'остан', 'хватит'];
  const EXTRA = ['еще', 'плюс', 'дополнительн'];
  const ADD = ['добав', 'прибав', 'докуп'];
  const RISE = ['увелич', 'вырос', 'выраст', 'расшир'];  // прибавка только с «на»: «выросли на 5»
  const MORE = [...EXTRA, ...ADD];
  const LESS = ['минус', 'убер', 'убав', 'уволи', 'ушл', 'ушел', 'сократ'];
  // Число относится к ближайшему глаголу. Глагол узнаём по окончанию; PLAIN — слова продления, при них число — итог.
  const VERB = /(..л[аои](с[ья])?|[иь]те(сь)?|йте(сь)?|[аяеиуы]ть(ся)?|[сй]ти|[аяу]ем|[чпвдл]им)$/;
  const PLAIN = /^(продл|пролонг|(по|рас|под)?сч[ие]т|оформ|сдела|(под)?скаж|назов|напиш|ответ|узна|хоте|стои|был|быть)/;
  const NOT_VERB = ['около', 'начала', 'здравствуйте', 'давайте'];
  const word = (k) => tokens[k]?.word ?? '';
  const starts = (w, stems) => stems.some((s) => (s.length < 4 ? w === s : w.startsWith(s)));
  // «Ещё год», «ещё на 2 года», «добавьте год»: прибавляют срок, а не людей. «Добавим на год 5 мест» — людей.
  const TERM = /^(мес(?!т)|квартал|полгод|полугод|пол$|полтор|полутор|год|лет$|двухлет|трехлет)/;
  const addsTerm = (k) => {
    if (!starts(word(k), MORE)) return false;
    if (['еще', 'плюс'].includes(word(k + 1))) return addsTerm(k + 1);
    const j = starts(word(k), EXTRA) && ['на', 'за'].includes(word(k + 1)) ? k + 2 : k + 1;
    return Boolean(tokens[j]?.term) || TERM.test(word(j));
  };
  const seatsKind = (n, now) => {
    const i = tokens.findIndex((t) => t.n === n && !t.term);
    const after = [word(i + 1), word(i + 2)];
    if (word(i - 1) === 'на' && after.includes('меньше')) return 'less';
    if (/^(нов|дополнит)/.test(after[0])) return 'more';
    const beside = (k) => tokens[k]?.part === tokens[i].part;
    if (word(i - 1) === 'на' && tokens.some((t, k) => beside(k) && word(k) === 'больше')) return 'more';
    const grown = tokens.some((t, k) => starts(word(k), [...ADD, ...RISE]) && !addsTerm(k));
    const total = grown && n <= now ? 'unclear' : 'total';
    for (let k = i - 1; k >= 0 && (i - k <= 3 || beside(k)); k--) {
      if (addsTerm(k)) continue;
      const near = i - k <= 3;
      if (near && starts(word(k), LESS)) return 'less';
      if ((near && starts(word(k), EXTRA)) || (beside(k) && starts(word(k), ADD))) return 'more';
      if (beside(k) && starts(word(k), RISE)) return word(i - 1) === 'на' ? 'more' : 'unclear';
      if (near && starts(word(k), TOTAL) && word(k - 1) !== 'у') return total;  // «нас 14», но не «у нас появилось 5»
    }
    if ([i + 1, i + 2].some((k) => beside(k) && !addsTerm(k) && starts(word(k), [...ADD, 'дополнительн']))) return 'more';
    const plain = (w) => PLAIN.test(w) || ['продлите', 'продлить', 'посчитайте'].some((y) => near1(w, y));
    const verbs = tokens.flatMap((t, k) => (beside(k) && !NOT_VERB.includes(word(k)) && (plain(word(k)) || VERB.test(word(k))) ? [k] : []));
    const verb = verbs.findLast((k) => k < i) ?? verbs[0];
    if (verb !== undefined && !plain(word(verb))) return 'unclear';
    if (tokens.some((t, k) => beside(k) && word(k) === 'к' && /^(наш|нынешн|текущ|имеющ)/.test(word(k + 1)))) return 'unclear';
    if (grown && !['нужно', 'надо'].some((w) => [word(i - 1), word(i - 2), word(i - 3)].includes(w))) return 'unclear';
    // «Ещё на год и 5 сотрудников»: итог здесь — только «сотрудников 13», «на 13», «для 13».
    const stretched = tokens.some((t, k) => k < i && addsTerm(k));
    return stretched && !PEOPLE.test(word(i - 1)) && !['на', 'для'].includes(word(i - 1)) ? 'unclear' : total;
  };

  // Согласие: в реплике есть прямое «да» и нет ни одного слова, которое может его менять.
  // Список закрытый: незнакомое слово означает «переспросить», а не «оформить».
  const YES = ['да', 'даа', 'ок', 'окей', 'ага', 'угу', 'хорошо', 'давайте', 'конечно', 'верно', 'правильно', 'подходит',
    'устраивает', 'годится', 'согласен', 'согласна', 'согласны', 'подтверждаю', 'подтверждаем', 'оформляйте', 'оформляем',
    'оформите', 'оформляй', 'продлевайте', 'продлеваем', 'продлите', 'записывайте', 'запишите', 'записываем', 'бронируйте',
    'забронируйте', 'беру', 'берем', 'договорились', 'принято', 'ok', 'okay', 'давай'];
  const CALM = ['все', 'так', 'это', 'эти', 'нас', 'нам', 'меня', 'мне', 'мы', 'я', 'на', 'за', 'и', 'с', 'в', 'по', 'этих',
    'таких', 'условиях', 'условия', 'условиями', 'цена', 'цену', 'ценой', 'новая', 'новую', 'новой', 'новые', 'сумма', 'сумму',
    'суммой', 'расчет', 'расчетом', 'предложение', 'предложением', 'продление', 'подписка', 'подписку', 'встреча', 'встречу',
    'время', 'тогда', 'пожалуйста', 'спасибо', 'благодарю', 'отлично', 'супер', 'понятно', 'ясно', 'готовы', 'готов',
    'готова', 'полностью', 'точно', 'добрый', 'день', 'здравствуйте', 'привет', 'мест', 'места', 'место', 'человек',
    'лицензий', 'лицензии', 'лицензия', 'тариф', 'можно', 'оформлять', 'ну', 'что', 'же',
    'месяц', 'месяца', 'месяцев', 'мес', 'год', 'года', 'лет', 'полгода', 'квартал'];
  const near1 = (x, y) => {  // «афармляйте» пишут на слух, поэтому о и а равны; плюс одна опечатка в длинном слове
    const [a, b] = [x, y].map((w) => w.replace(/о/g, 'а'));
    if (a === b) return true;
    if (a.startsWith('не') !== b.startsWith('не')) return false;
    if (a.length < 7 || Math.abs(a.length - b.length) > 1) return false;
    let i = 0;
    while (i < a.length && a[i] === b[i]) i++;
    return a.slice(i + 1) === b.slice(i + 1) || a.slice(i + 1) === b.slice(i) || a.slice(i) === b.slice(i + 1);
  };
  // known — числа и срок, на которые клиент уже смотрит: повторить их можно, назвать другие — нет.
  const clearYes = (known = { numbers: [], months: null }) => {
    if (text.includes('?')) return false;
    const said = read(low.replace(/вопросов (больше )?нет|нет вопросов|без изменений/g, ''));
    const plain = said.tokens.filter((t) => t.word).map((t) => t.word);
    const yes = plain.filter((w) => YES.some((y) => near1(w, y)));
    // «Хорошо, спасибо, понятно» — вежливость, а «сумма за год, да» — вопрос без знака.
    if (yes.every((w) => w === 'хорошо') && plain.some((w) => ['спасибо', 'понятно', 'ясно'].includes(w))) return false;
    if (yes.length === 1 && yes[0] === 'да' && plain.length > 2 && plain.at(-1) === 'да') return false;
    return yes.length > 0
      && plain.every((w) => [...YES, ...CALM].some((y) => near1(w, y)))
      && said.termsAre(known.months)
      && said.tokens.every((t) => t.n === undefined || (t.term && !t.year) || known.numbers.includes(t.n));
  };
  const termsAre = (m) => [...months].every((x) => x === m);
  return { low, words, tokens, termsAre, has, spoken, ground, seatsKind, clearYes };
};
