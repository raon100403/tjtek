const $ = (selector) => document.querySelector(selector);
let socket = null;
let testMode = false;
let renderedRound = null;
let renderedPhase = null;
let revealTimers = [];
let stageTimer = null;
const PROTOCOL_VERSION = 6;
const CARD_REVEAL_GAP = 360;
const CARD_FLIP_DURATION = 520;
const STAGE_OVERLAY_DURATION = 2000;

function setConnection(label, connected) {
  $('#connection').innerHTML = `<span class="dot"></span> ${label}`;
  $('#connection').classList.toggle('online', connected);
}

function showError(message) {
  for (const box of [$('#lobbyError'), $('#roomError')]) {
    box.textContent = message;
    box.hidden = !message;
  }
}

function cardElement(id) {
  const img = document.createElement('img');
  img.className = 'card';
  img.src = `/cards/${encodeURIComponent(id)}.svg`;
  img.alt = `${Number(id.slice(0, 2))}월 ${id.split('-')[1] === 'gwang' ? '광' : id.split('-')[1] === 'yeol' ? '열끗' : '띠'} 패`;
  return img;
}

function cardBack() {
  const back = document.createElement('div');
  back.className = 'card card-back';
  back.setAttribute('aria-label', '뒷면 카드');
  back.innerHTML = '<span>花</span>';
  return back;
}

function revealCard(id, seat, cardIndex) {
  const card = document.createElement('div');
  card.className = 'card card-flip';
  card.dataset.revealCard = '';
  card.dataset.seat = seat;
  card.dataset.cardIndex = cardIndex;
  card.setAttribute('aria-label', '공개 대기 중인 카드');

  const inner = document.createElement('div');
  inner.className = 'card-flip-inner';
  const back = cardBack();
  back.className = 'card-face card-back';
  const front = cardElement(id);
  front.className = 'card-face card-front';
  inner.append(back, front);
  card.append(inner);
  return card;
}

function renderSeat(element, player, label, active, seat, revealing = false) {
  element.replaceChildren();
  if (player) element.dataset.playerSeat = seat;
  else delete element.dataset.playerSeat;
  element.classList.toggle('active', active);
  element.classList.toggle('spectating', Boolean(player?.spectating));
  const header = document.createElement('div');
  header.className = 'seat-header';
  const badge = document.createElement('span');
  badge.className = 'seat-badge';
  badge.textContent = label;
  const name = document.createElement('strong');
  name.textContent = player ? player.name : '상대 대기 중';
  const chips = document.createElement('span');
  chips.className = 'chip-count';
  chips.textContent = player ? `${player.chips} CHIP` : '—';
  const lives = document.createElement('span');
  lives.className = 'life-count';
  lives.textContent = player ? player.spectating ? '♥ 0/2 · 관전 중' : `♥ ${player.lives}/2` : '';
  header.append(badge, name, chips, lives);
  const cards = document.createElement('div');
  cards.className = 'card-row';
  if (player) {
    for (let i = 0; i < player.card_count; i++) {
      const shouldFlip = revealing && !player.folded && player.cards[i];
      cards.append(shouldFlip ? revealCard(player.cards[i], seat, i) : player.cards[i] ? cardElement(player.cards[i]) : cardBack());
    }
  }
  if (!player || !player.card_count) {
    const placeholder = document.createElement('span');
    placeholder.className = 'cards-placeholder';
    placeholder.textContent = player?.spectating ? '관전 중' : '패가 놓일 자리';
    cards.append(placeholder);
  }
  const rank = document.createElement('span');
  rank.className = 'rank-label';
  rank.textContent = revealing && !player?.folded ? '' : player?.rank || '';
  const betting = document.createElement('div');
  betting.className = 'bet-detail';
  const history = document.createElement('div');
  history.className = 'bet-history';
  const actionNames = { fold: '다이', ddadang: '따당', call: '콜', quarter: '쿼터', half: '하프', allin: '올인' };
  if (player?.card_count && !player.bet_history?.length) {
    const waiting = document.createElement('span');
    waiting.className = 'bet-empty';
    waiting.textContent = '아직 베팅 전';
    history.append(waiting);
  }
  for (const action of player?.bet_history || []) {
    const entry = document.createElement('span');
    entry.className = `bet-entry ${action.kind === 'fold' ? 'is-fold' : ''}`;
    entry.textContent = action.kind === 'fold' ? '다이 · 판 포기' : `${actionNames[action.kind]} · ${action.amount}칩`;
    entry.title = `이번 판 누적 베팅 ${action.round_total}칩`;
    history.append(entry);
  }
  betting.append(history);
  if (player?.card_count) {
    const total = document.createElement('span');
    total.className = 'bet-total';
    total.textContent = `이번 판 누적 ${player.committed}칩`;
    betting.append(total);
  }
  element.append(header, cards, rank, betting);
}

function rankHelp(rank) {
  if (rank === '13광땡') return '1월 광과 3월 광의 조합으로, 이 덱에서 가장 높은 족보입니다.';
  if (rank.endsWith('땡')) return '같은 월의 패 두 장입니다. 숫자가 높은 땡이 더 강합니다.';
  if (rank === '알리') return '1월패와 2월패 조합입니다. 모든 끗보다 높습니다.';
  if (rank === '갑오') return '1월패와 9월패 조합입니다. 알리 다음으로 높습니다.';
  if (rank === '망통') return '두 월 숫자의 합에서 일의 자리가 0인 패입니다.';
  return '두 월 숫자를 더한 값의 일의 자리입니다. 숫자가 높을수록 강합니다.';
}

function renderLobby(data) {
  $('#lobbyScreen').hidden = false;
  $('#gameScreen').hidden = true;
  const players = data.players.filter(Boolean);
  const ready = players.length >= 2;
  $('#lobbyStatus').textContent = data.test_mode
    ? ready ? `연습 상대 ${players.length - 1}명이 준비됐습니다. 게임 시작을 누르세요.`
      : '빈 자리의 + 버튼을 눌러 연습 상대를 추가하세요.'
    : ready ? `${players.length}명이 모였습니다. 게임 시작을 누르면 게임방으로 이동합니다.`
      : '다른 플레이어를 기다리고 있습니다. 2~4명이 모이면 시작할 수 있습니다.';
  const list = $('#lobbyPlayers');
  for (const row of list.querySelectorAll('.lobby-player')) {
    const seat = Number(row.dataset.seat);
    const player = data.players[seat];
    const addButton = row.querySelector('.add-bot');
    const status = row.querySelector('.slot-status');
    row.querySelector('.slot-name').textContent = player?.name || '빈 자리';
    addButton.hidden = !(data.test_mode && !player && seat !== data.seat);
    status.hidden = !addButton.hidden;
    status.textContent = data.seat === seat ? '나' : player?.is_bot ? 'AI 상대' : player ? '입장 완료' : '대기 중';
  }
  $('#joinForm').hidden = true;
  $('#lobbyControls').hidden = false;
  $('#startButton').hidden = !ready;
  $('#testModeButton').classList.toggle('testing', data.test_mode);
  $('#testModeButton').title = data.test_mode ? '연습 종료하고 로비로' : '혼자 테스트하기';
}

function finishedStatus(data) {
  return data.can_continue
    ? '결과를 확인하세요. 잠시 후 다음 판이 자동으로 시작됩니다.'
    : '최종 승자가 결정됐습니다. 게임 나가기 버튼으로 로비에 돌아갈 수 있습니다.';
}

function renderGame(data, revealing = false) {
  $('#lobbyScreen').hidden = true;
  $('#gameScreen').hidden = false;
  const mine = data.seat;
  const displayedPlayers = data.players.map((player, seat) => player && revealing
    ? {
      ...player,
      chips: data.reveal_chips?.[seat] ?? player.chips,
      lives: data.reveal_lives?.[seat] ?? player.lives,
      spectating: (data.reveal_lives?.[seat] ?? player.lives) === 0,
    }
    : player);
  const opponents = displayedPlayers.map((player, seat) => ({ player, seat })).filter(({ player, seat }) => player && seat !== mine);
  // My cards are already visible throughout the round. Keep them face-up while
  // only the other players' cards take part in the showdown animation.
  renderSeat($('#self'), displayedPlayers[mine], '나', data.turn === mine, mine, false);
  ['#opponent', '#opponent2', '#opponent3'].forEach((selector, index) => {
    const element = $(selector);
    element.hidden = !opponents[index];
    if (opponents[index]) renderSeat(element, opponents[index].player, opponents[index].player.is_bot ? '연습 상대' : `상대 ${index + 1}`, data.turn === opponents[index].seat, opponents[index].seat, revealing);
  });
  $('#pot').textContent = revealing ? data.reveal_pot : data.pot;
  $('#message').textContent = revealing ? '카드를 공개합니다…' : data.message;
  const myTurn = data.phase === 'playing' && data.turn === mine && !data.players[mine]?.spectating;
  $('#statusText').textContent = revealing ? '상대 카드가 모두 공개된 뒤 결과가 표시됩니다.'
    : data.phase === 'finished' ? finishedStatus(data)
    : data.players[mine]?.spectating ? '목숨을 모두 사용해 관전 중입니다. 남은 플레이어의 경기를 볼 수 있습니다.'
    : myTurn ? data.opening_restricted ? '첫 두 차례는 하프 또는 다이만 선택할 수 있습니다.' : '당신 차례입니다. 행동을 선택하세요.'
      : '상대의 선택을 기다리고 있습니다.';
  $('#actionButtons').hidden = !myTurn;
  const rank = data.players[mine]?.rank;
  $('#myRank').hidden = !rank || revealing;
  if (rank) {
    $('#myRankName').textContent = rank;
    $('#myRankHelp').textContent = rankHelp(rank);
  }
  const names = { fold: '다이', ddadang: '따당', call: '콜', quarter: '쿼터', half: '하프', allin: '올인' };
  for (const button of $('#actionButtons').querySelectorAll('button[data-action]')) {
    const amount = data.actions[button.dataset.action];
    button.disabled = amount === null;
    button.textContent = amount > 0 ? `${names[button.dataset.action]} · ${amount}칩` : names[button.dataset.action];
  }
}

function clearRevealTimers() {
  for (const timer of revealTimers) clearTimeout(timer);
  revealTimers = [];
}

function clearStageOverlay() {
  if (stageTimer !== null) clearTimeout(stageTimer);
  stageTimer = null;
  $('#stageOverlay').hidden = true;
  $('.shell').inert = false;
}

function showStageOverlay(kicker, title, description, onComplete) {
  clearStageOverlay();
  $('#stageKicker').textContent = kicker;
  $('#stageTitle').textContent = title;
  $('#stageDescription').textContent = description;
  $('.shell').inert = true;
  $('#stageOverlay').hidden = false;
  stageTimer = setTimeout(() => {
    stageTimer = null;
    $('#stageOverlay').hidden = true;
    $('.shell').inert = false;
    onComplete?.();
  }, STAGE_OVERLAY_DURATION);
}

function showResultStage(data) {
  const details = data.message.startsWith(`${data.result_title} · `)
    ? data.message.slice(data.result_title.length + 3)
    : data.message;
  showStageOverlay(
    `ROUND ${data.round_number}`,
    data.result_title,
    details,
    () => finishReveal(data),
  );
}

function finishReveal(data) {
  $('#message').textContent = data.message;
  $('#statusText').textContent = finishedStatus(data);
  $('#pot').textContent = data.pot;
  data.players.forEach((player, seat) => {
    if (!player) return;
    const element = seat === data.seat
      ? $('#self')
      : document.querySelector(`.seat[data-player-seat="${seat}"]`);
    const chips = element?.querySelector('.chip-count');
    if (chips) chips.textContent = `${player.chips} CHIP`;
    const lives = element?.querySelector('.life-count');
    if (lives) lives.textContent = player.spectating ? '♥ 0/2 · 관전 중' : `♥ ${player.lives}/2`;
    element?.classList.toggle('spectating', Boolean(player.spectating));
    if (player.folded || !player.rank) return;
    const rank = element?.querySelector('.rank-label');
    if (rank) rank.textContent = player.rank;
  });
  const myRank = data.players[data.seat]?.rank;
  $('#myRank').hidden = !myRank;
  if (myRank) {
    $('#myRankName').textContent = myRank;
    $('#myRankHelp').textContent = rankHelp(myRank);
  }
  $('.table-felt').classList.add('reveal-complete');
}

function startReveal(data) {
  clearRevealTimers();
  $('.table-felt').classList.remove('reveal-complete');
  const cards = [...document.querySelectorAll('[data-reveal-card]')];
  if (!cards.length) {
    showResultStage(data);
    return;
  }
  cards.forEach((card, index) => {
    revealTimers.push(setTimeout(() => {
      card.classList.add('is-flipped');
      card.setAttribute('aria-label', card.querySelector('.card-front')?.alt || '공개된 카드');
      $('#message').textContent = `카드를 공개합니다… ${index + 1}/${cards.length}`;
    }, index * CARD_REVEAL_GAP));
  });
  const finishedAt = (cards.length - 1) * CARD_REVEAL_GAP + CARD_FLIP_DURATION;
  revealTimers.push(setTimeout(() => showResultStage(data), finishedAt));
}

function render(data) {
  const changedRoundOrPhase = renderedPhase !== data.phase || renderedRound !== data.round_number;
  const isNewRound = data.phase === 'playing' && changedRoundOrPhase;
  const isNewResult = data.phase === 'finished' && changedRoundOrPhase;
  const isNewShowdown = isNewResult && data.showdown;
  if (changedRoundOrPhase) {
    clearRevealTimers();
    clearStageOverlay();
  }
  testMode = data.test_mode;
  document.body.classList.toggle('in-game', data.phase !== 'waiting');
  setConnection(testMode ? '1인 테스트 모드' : '테이블 연결됨', true);
  if (data.phase === 'waiting') renderLobby(data);
  else renderGame(data, isNewShowdown);
  renderedPhase = data.phase;
  renderedRound = data.round_number;
  if (isNewRound) {
    showStageOverlay(
      `ROUND ${data.round_number}`,
      '베팅 단계',
      '패를 확인하고 차례에 맞춰 베팅하세요.',
    );
  } else if (isNewShowdown) {
    showStageOverlay(
      `ROUND ${data.round_number}`,
      '카드 공개',
      '잠시 후 상대의 카드를 순차적으로 공개합니다.',
      () => startReveal(data),
    );
  } else if (isNewResult) {
    showResultStage(data);
  }
}

function send(message) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

function leave() {
  if (socket?.readyState === WebSocket.OPEN) send({ type: 'leave' });
  socket?.close();
}

function showUnjoinedLobby() {
  clearRevealTimers();
  clearStageOverlay();
  document.body.classList.remove('in-game');
  $('#lobbyScreen').hidden = false;
  $('#gameScreen').hidden = true;
  $('#joinForm').hidden = false;
  $('#joinForm button').disabled = false;
  $('#lobbyControls').hidden = true;
  for (const row of $('#lobbyPlayers').querySelectorAll('.lobby-player')) {
    row.querySelector('.slot-name').textContent = '빈 자리';
    row.querySelector('.slot-status').textContent = '대기 중';
    row.querySelector('.slot-status').hidden = false;
    row.querySelector('.add-bot').hidden = true;
  }
  $('#lobbyStatus').textContent = '이름을 입력해 참여하거나 로고를 눌러 혼자 연습해 보세요.';
  $('#testModeButton').classList.remove('testing');
  $('#testModeButton').title = '혼자 테스트하기';
  setConnection('로비', false);
}

function connect(name, practice) {
  if (socket) return showError('이미 테이블에 입장했습니다.');
  showError('');
  $('#joinForm button').disabled = true;
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const ws = new WebSocket(`${protocol}//${location.host}/ws`);
  socket = ws;
  setConnection('연결 중', false);
  ws.addEventListener('open', () => ws.send(JSON.stringify({ type: 'join', name, test_mode: practice })));
  ws.addEventListener('message', (event) => {
    const data = JSON.parse(event.data);
    if (data.type === 'error') showError(data.message);
    if (data.type === 'state') {
      if (data.protocol_version !== PROTOCOL_VERSION) {
        ws.close();
        showError('실행 중인 서버가 이전 버전입니다. 서버를 종료하고 uv run tjtek으로 다시 실행해 주세요.');
        return;
      }
      showError('');
      render(data);
    }
  });
  ws.addEventListener('close', () => {
    if (socket !== ws) return;
    socket = null;
    testMode = false;
    showUnjoinedLobby();
  });
  ws.addEventListener('error', () => showError('서버에 연결할 수 없습니다.'));
}

$('#joinForm').addEventListener('submit', (event) => {
  event.preventDefault();
  const name = $('#name').value.trim();
  if (name) connect(name, false);
});
$('#lobbyPlayers').addEventListener('click', (event) => {
  const button = event.target.closest('button.add-bot');
  if (button) send({ type: 'add_bot', seat: Number(button.dataset.seat) });
});
$('#testModeButton').addEventListener('click', () => {
  if (testMode) leave();
  else if (socket) showError('테이블에서 나온 뒤 1인 테스트 모드에 들어갈 수 있습니다.');
  else connect($('#name').value.trim() || '테스트 플레이어', true);
});
$('#startButton').addEventListener('click', () => send({ type: 'start' }));
$('#lobbyLeaveButton').addEventListener('click', leave);
$('#roomLeaveButton').addEventListener('click', leave);
$('#actionButtons').addEventListener('click', (event) => {
  const button = event.target.closest('button[data-action]');
  if (button) send({ type: 'act', action: button.dataset.action });
});
