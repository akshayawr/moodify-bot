// Guess the Song, Song Battle and shareable cards. Uses the players and helpers in index.html.

const tidy = text => text.replace(/\s*[([](feat|from|with|ft)\b.*?[)\]]/gi, '').trim() || text
const big = song => song.thumb.replace('100x100bb', '600x600bb')
const post = async body => (await api(body)).json()
const likedIds = () => memory.liked.map(s => s.id).filter(Boolean)
function love(song) {
  if (!swiped(song)) memory.liked.push({ id: song.id, title: song.title, artist: song.artist, link: song.link, art: big(song) })
  remember()
}
function picture(src) { const img = el('img'); img.src = src; img.alt = ''; return img }
function credit(song) { const row = el('div', 'credit'); row.append(...appleCredit(song.link)); return row }
function glow(song) {
  $('glow').style.backgroundImage = `url("${song.thumb}")`
  $('glow').classList.add('on')
}
function stopGames() { clearTimeout(game.timer); game.token++; battle.token++; audio.pause() }

/* ---- Guess the Song ---- */
const CATEGORIES = ['Global hits', 'Tamil', 'Bollywood', 'K-pop', 'Songs I loved']
const game = { category: CATEGORIES[0], rounds: [], streak: 0, seconds: 3, timer: 0, token: 0, round: null }
memory.best ||= 0
memory.played ||= []

function showBest() { $('guessBest').textContent = memory.best ? `Best streak: ${memory.best}` : 'Name it in 3 seconds' }
function openGuess() {
  const enough = likedIds().length >= 5
  if (!enough && game.category === 'Songs I loved') game.category = CATEGORIES[0]
  $('guessChips').replaceChildren(...CATEGORIES.filter(c => enough || c !== 'Songs I loved').map(name => {
    const chip = el('button', 'chip', name)
    chip.setAttribute('aria-pressed', name === game.category)
    chip.onclick = () => { game.category = name; openGuess() }
    return chip
  }))
  $('guessNote').textContent = memory.best ? `Your best streak is ${memory.best}.` : ''
  $('guessGo').disabled = false
  screen('guessSetup')
}
async function moreRounds() {
  const { rounds } = await post({ action: 'guess', category: game.category, had: memory.played, liked_ids: likedIds() })
  game.rounds.push(...rounds.filter(r => !game.rounds.some(q => q.song.id === r.song.id)))
}
async function startGuess() {
  unlock()
  const token = ++game.token
  game.streak = 0; game.rounds = []
  $('guessGo').disabled = true
  $('guessNote').textContent = 'Shuffling songs'
  try {
    await moreRounds()
    if (token !== game.token) return
    if (!game.rounds.length) throw new Error('no songs')
    screen('guess'); nextRound()
  } catch {
    if (token === game.token) $('guessNote').textContent = "Couldn't load the songs. Try again."
  }
  $('guessGo').disabled = false
}
function playClip() {
  clearTimeout(game.timer)
  audio.currentTime = 0
  const round = game.round
  $('clip').classList.add('on')
  $('clipText').textContent = `${game.seconds} seconds`
  // Count from when the sound really starts, which can lag on a weak signal
  const started = () => {
    audio.removeEventListener('playing', started)
    if (game.round !== round || round.done) return
    clearTimeout(game.timer)
    game.timer = setTimeout(() => { if (!round.done) { audio.pause(); clipDone() } }, game.seconds * 1000)
  }
  audio.addEventListener('playing', started)
  audio.play().catch(clipDone)
}
function clipDone() { $('clip').classList.remove('on'); $('clipText').textContent = 'Play again' }
function nextRound() {
  const round = game.round = game.rounds.shift()
  game.seconds = 3
  memory.played = [...memory.played, round.song.id].slice(-400); remember()
  $('glow').classList.remove('on')
  $('streak').textContent = `Streak ${game.streak}`
  $('clip').hidden = $('longer').hidden = false
  $('guessReveal').hidden = $('guessNext').hidden = true
  $('answers').replaceChildren(...round.options.map(option => {
    const button = el('button'), words = el('span')
    words.append(el('b', '', tidy(option.title)), el('small', '', option.artist))
    button.append(words)
    button.onclick = () => guess(option, button)
    button.dataset.id = option.id
    return button
  }))
  listen(round.song); audio.pause()
  playClip()
  if (game.rounds[0]) ready(game.rounds[0].song)
  if (game.rounds.length < 3) moreRounds().catch(() => {})
}
function guess(option, button) {
  const round = game.round, right = option.id === round.song.id
  if (round.done) return
  round.done = true
  clearTimeout(game.timer)
  buzz(right ? 'medium' : 'heavy')
  for (const b of $('answers').children) {
    b.disabled = true
    if (+b.dataset.id === round.song.id) { b.className = 'right'; b.append(el('em', '', right ? 'Yes!' : 'It was this')) }
    else if (b === button) { b.className = 'wrong'; b.append(el('em', '', 'Nope')) }
    else b.className = 'fade'
  }
  if (right) game.streak++
  const record = game.streak > memory.best
  if (record) memory.best = game.streak
  remember(); showBest()
  $('streak').textContent = right ? `Streak ${game.streak}` : `Final streak ${game.streak}${record || (game.streak && game.streak === memory.best) ? ', your best' : ''}`
  // The rest of the preview plays with a link to the full song
  const heart = el('button', 'chip', swiped(round.song) ? 'In your taste' : 'Add to my loves')
  heart.onclick = () => { love(round.song); heart.textContent = 'Added'; heart.disabled = true }
  heart.disabled = swiped(round.song)
  $('guessReveal').replaceChildren(picture(big(round.song)), credit(round.song), heart)
  if (!right && game.streak) {
    const share = el('button', 'chip', 'Make a score card')
    share.onclick = () => makeCard({
      kicker: 'Guess the Song', title: `${game.streak} in a row`, lines: [game.category, 'Three seconds each. Beat that.'],
      bars: Array.from({ length: Math.min(30, game.streak) }, (_, i, all = Math.min(30, game.streak)) => .25 + .75 * (i + 1) / all),
      caption: game.streak > 30 ? 'The last 30 songs I got right.' : 'One bar for every song I got right.',
      seed: `${game.streak}${game.category}`, back: 'guess',
    })
    heart.replaceWith(share)
  }
  $('clip').hidden = $('longer').hidden = true
  $('guessReveal').hidden = $('guessNext').hidden = false
  $('guessNext').textContent = right ? 'Next song' : 'Play again'
  glow(round.song)
  audio.play().catch(() => {})
}
$('openGuess').onclick = openGuess
$('guessGo').onclick = startGuess
$('clip').onclick = playClip
$('longer').onclick = () => { game.seconds = Math.min(15, game.seconds + 3); playClip() }
$('guessNext').onclick = async () => {
  if ($('guessNext').textContent === 'Play again') { stopGames(); return openGuess() }
  if (game.rounds.length) return nextRound()
  const token = game.token
  $('guessNext').disabled = true
  try { await moreRounds() } catch {}
  $('guessNext').disabled = false
  if (token !== game.token) return
  if (game.rounds.length) nextRound()
  else { stopGames(); openGuess() }
}

/* ---- Song Battle ---- */
const battle = { songs: [], winners: [], token: 0, champion: null, beaten: [] }
const STAGES = { 8: 'Quarter-final', 4: 'Semi-final', 2: 'The final' }

async function startBattle() {
  unlock()
  const token = ++battle.token
  $('battleRound').textContent = ''
  $('battleNote').textContent = 'Lining up the songs'
  $('ring').replaceChildren()
  screen('battle')
  try {
    const { songs, loved } = await post({ action: 'battle', liked_ids: likedIds() })
    if (token !== battle.token) return
    Object.assign(battle, { songs, winners: [], beaten: [], size: songs.length, loved })
    nextFight()
  } catch {
    if (token !== battle.token) return
    const retry = el('button', 'chip', 'Try again')
    retry.onclick = startBattle
    $('battleNote').textContent = "Couldn't load the songs."
    $('ring').replaceChildren(retry)
  }
}
function nextFight() {
  if (battle.songs.length < 2) {
    if (battle.winners.length === 1) return crown(battle.winners[0])
    battle.songs = battle.winners; battle.winners = []; battle.size = battle.songs.length
  }
  const pair = battle.songs.splice(0, 2)
  const fight = battle.winners.length + 1, fights = battle.size / 2
  $('battleRound').textContent = STAGES[battle.size] + (fights > 1 ? ` ${fight} of ${fights}` : '')
  $('battleNote').textContent = battle.size === 8 && fight === 1
    ? (battle.loved ? 'With songs you loved. Tap a cover to hear it.' : 'Tap a cover to hear it.') : 'Which one stays?'
  const cards = pair.map(song => {
    const card = el('article', 'fighter'), cover = el('button', 'listen'), facts = el('div', 'facts'), pick = el('button', 'pick', 'This one')
    cover.append(picture(big(song)), el('span', '', 'Listen'))
    cover.setAttribute('aria-label', `Listen to ${song.title}`)
    const play = () => {
      const playing = card.classList.contains('on') && !audio.paused
      for (const other of cards) { other.classList.remove('on'); other.querySelector('.listen span').textContent = 'Listen' }
      if (playing) return audio.pause()
      card.classList.add('on'); cover.lastChild.textContent = 'Playing'
      glow(song); listen(song)
      // Some phones block sound until the first tap
      setTimeout(() => { if (audio.paused && card.classList.contains('on')) { card.classList.remove('on'); cover.lastChild.textContent = 'Listen' } }, 700)
    }
    cover.onclick = play
    card.play = play
    pick.onclick = () => {
      if (battle.picked) return
      battle.picked = true
      buzz('medium')
      const token = battle.token
      for (const other of cards) other.classList.add(other === card ? 'won' : 'lost')
      battle.winners.push(song); battle.beaten.unshift(pair.find(s => s !== song))
      setTimeout(() => { if (token === battle.token) nextFight() }, 450)
    }
    facts.append(el('h2', '', tidy(song.title)), el('p', '', song.artist), pick, credit(song))
    card.append(cover, facts)
    return card
  })
  battle.picked = false
  $('ring').replaceChildren(...cards)
  cards[0].play()
  ready(pair[1])
}
function crown(song) {
  battle.champion = song
  love(song)
  $('championSong').replaceChildren(picture(big(song)), el('h1', '', tidy(song.title)), el('p', 'lead', song.artist), credit(song))
  screen('champion'); $('champion').scrollTop = 0
  glow(song); listen(song)
  try { tg.HapticFeedback.notificationOccurred('success') } catch {}
}
$('openBattle').onclick = startBattle
$('battleAgain').onclick = startBattle
$('championCard').onclick = () => makeCard({
  kicker: 'Song Battle champion', title: tidy(battle.champion.title), lines: [battle.champion.artist],
  list: { heading: 'Last ones standing', songs: battle.beaten.slice(0, 3) },
  // Newest loser first: 1 lost the final, 2 the semis, 4 the first round
  bars: [.2, .2, .45, .7, 1, .45, .2, .2], caption: '8 songs went in. The tallest one won.', seed: battle.champion.title, back: 'champion',
})

/* ---- Cards ---- */
const INKS = [['#ff5c7a', '#17111f', '#fff6ec'], ['#ffc24b', '#17111f', '#17111f'], ['#3d5afe', '#ffc24b', '#fff6ec'], ['#0f8a6a', '#ffc24b', '#fff6ec'], ['#7a2fd0', '#ff8fa3', '#fff6ec'], ['#f4542c', '#17111f', '#fff6ec']]
const hash = text => {
  let n = 7
  for (const c of text) n = Math.imul(n ^ c.codePointAt(0), 2654435761) >>> 0
  return (n ^ (n >>> 15)) >>> 0
}

// Words only: Apple's cover art has to stay next to its Apple Music button
async function drawCard({ kicker, title, lines = [], list, bars, caption, seed }) {
  const W = 1080, H = 1920, M = 90
  const canvas = el('canvas'); canvas.width = W; canvas.height = H
  const c = canvas.getContext('2d')
  const font = (weight, size) => `${weight} ${size}px "Bricolage Grotesque", system-ui, sans-serif`
  await Promise.all([400, 600, 800].map(weight => document.fonts.load(font(weight, 60)).catch(() => {})))
  const [paper, accent, ink] = INKS[hash(seed) % INKS.length]
  c.fillStyle = paper; c.fillRect(0, 0, W, H)
  c.textBaseline = 'alphabetic'

  const wrap = (text, width) => {
    const rows = ['']
    for (const word of text.split(/\s+/)) {
      const longer = `${rows.at(-1)} ${word}`.trim()
      if (c.measureText(longer).width <= width || !rows.at(-1)) rows[rows.length - 1] = longer
      else rows.push(word)
    }
    return rows
  }
  const clip = (text, width) => {
    if (c.measureText(text).width <= width) return text
    const letters = [...text]
    while (letters.length && c.measureText(letters.join('') + '…').width > width) letters.pop()
    return letters.join('').trim() + '…'
  }

  // Every bar stands for something real, and the caption says what
  const gap = bars.length > 12 ? 10 : 20, width = Math.min(150, (W - 2 * M - gap * (bars.length - 1)) / bars.length)
  const floor = 1060, tallest = 330

  c.fillStyle = ink
  c.font = font(600, 42); c.fillText(kicker, M, 190)
  let size = 178, rows
  do { c.font = font(800, size -= 8); rows = wrap(title, W - 2 * M) } while (size > 76 && (rows.length > 3 || rows.some(r => c.measureText(r).width > W - 2 * M) || rows.length * size * .95 > 440))
  rows.slice(0, 4).forEach((row, i) => c.fillText(clip(row, W - 2 * M), M - size * .04, 250 + size * .8 + i * size * .95))

  c.fillStyle = accent
  bars.forEach((height, i) => {
    const h = Math.max(width, Math.min(1, height) * tallest), x = M + i * (width + gap)
    c.beginPath(); c.roundRect(x, floor - h, width, h, Math.min(width / 2, 22)); c.fill()
  })
  c.fillStyle = ink
  let y = floor + 34
  c.font = font(400, 32); c.fillText(caption, M, y += 30)
  y += 80
  for (const line of lines) { c.font = font(600, 50); c.fillText(clip(line, W - 2 * M), M, y); y += 66 }
  if (list?.songs.length) {
    y += 34
    c.font = font(400, 36); c.fillText(list.heading, M, y); y += 64
    for (const song of list.songs) {
      if (y > H - 190) break
      c.font = font(800, 46)
      const name = clip(tidy(song.title), 560)
      c.fillText(name, M, y)
      const after = M + c.measureText(name).width + 22
      c.font = font(400, 38); c.fillText(clip(song.artist, W - M - after), after, y)
      y += 66
    }
  }
  c.font = font(800, 42); c.fillText('Moodify', M, H - 90)
  c.font = font(400, 38); c.textAlign = 'right'; c.fillText('t.me/MyMoodifyBot', W - M, H - 90)
  return canvas.toDataURL('image/jpeg', .9)
}
let cardBack = 'start'
async function makeCard(options) {
  audio.pause()
  cardBack = options.back
  $('cardImage').src = await drawCard(options)
  $('cardNote').textContent = ''
  $('cardSend').disabled = false; $('cardSend').textContent = 'Send it to my chat'
  screen('cardView')
}
$('cardSend').onclick = async () => {
  $('cardSend').disabled = true; $('cardSend').textContent = 'Sending'
  try {
    await post({ action: 'card', image: $('cardImage').src.split(',')[1] })
    $('cardSend').textContent = 'Sent'
    $('cardNote').textContent = "It's in our chat. Save it, then post it to your Story."
    buzz('medium')
  } catch {
    $('cardSend').disabled = false; $('cardSend').textContent = 'Try again'
    $('cardNote').textContent = "I couldn't send it. Make sure you've sent /start to the bot."
  }
}
$('cardBack').onclick = () => screen(cardBack)
$('tasteCard').onclick = () => {
  const loves = memory.liked.map((s, i) => [i, 1]), passes = memory.passed.map((s, i) => [i, 0])
  // Weave loves and passes together, newest 26, with a little natural variation
  const swipes = [...loves, ...passes].sort((a, b) => a[0] - b[0]).slice(-26)
    .map(([i, loved]) => loved ? .72 + (hash(`l${i}`) % 28) / 100 : .1 + (hash(`p${i}`) % 18) / 100)
  makeCard({
    kicker: 'My taste is', title: lastTaste.name, lines: lastTaste.traits, bars: swipes, caption: 'Each bar is a swipe. Tall ones are loves.',
    list: { heading: 'Songs I loved', songs: memory.liked.slice(-5).reverse() }, seed: lastTaste.name, back: 'taste',
  })
}
document.querySelectorAll('.back').forEach(button => { button.onclick = () => { stopGames(); screen('start') } })
showBest()
