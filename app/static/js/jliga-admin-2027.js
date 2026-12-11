
// JLIGA_2027_MATCH_SIMILAR_V1
(function () {
  'use strict';

  if (!location.pathname.startsWith('/admin/')) return;

  const path = location.pathname;

  if (path === '/admin/tournaments') {
    document.querySelectorAll('a[href]').forEach(link => {
      const found = link.getAttribute('href').match(
        /^\/admin\/tournaments\/(\d+)\/(?:edit|teams|structure|schedule)\b/
      );

      if (
        !found ||
        link.parentElement.querySelector(
          '[data-jliga-add-match="' + found[1] + '"]'
        )
      ) return;

      const a = document.createElement('a');
      a.href = '/admin/matches/create?tournament_id='
        + encodeURIComponent(found[1]);
      a.textContent = ' + Создать матч';
      a.className = 'btn btn-sm btn-outline-primary ms-2';
      a.dataset.jligaAddMatch = found[1];
      link.insertAdjacentElement('afterend', a);
    });
  }

  if (path === '/admin/matches') {
    const id = new URLSearchParams(location.search)
      .get('tournament_id');

    document.querySelectorAll(
      'a[href*="/admin/matches/create"]'
    ).forEach(a => {
      if (id && /^\d+$/.test(id)) {
        a.href = '/admin/matches/create?tournament_id=' + id;
      }
    });
  }

  if (!/\/admin\/matches\/(?:create|\d+\/edit)$/.test(path)) {
    return;
  }

  const tournament = document.querySelector(
    'select[name="tournament_id"]'
  );
  const home = document.querySelector(
    'select[name="home_team_id"]'
  );
  const away = document.querySelector(
    'select[name="away_team_id"]'
  );

  if (!tournament || !home || !away) return;

  const form = tournament.form || home.form;
  const queryId = new URLSearchParams(location.search)
    .get('tournament_id');

  if (
    path.endsWith('/create') &&
    queryId &&
    [...tournament.options].some(o => o.value === queryId)
  ) {
    tournament.value = queryId;
  }

  let requestVersion = 0;

  async function updateTeams() {
    const current = ++requestVersion;
    const selected = tournament.value;
    const oldHome = home.value;
    const oldAway = away.value;

    for (const field of [home, away]) {
      field.replaceChildren(
        new Option('Загрузка участников...', '')
      );
      field.disabled = true;
    }

    try {
      if (!selected) throw new Error('Выберите турнир');

      const response = await fetch(
        '/admin/api/tournament-participants/'
        + encodeURIComponent(selected),
        {credentials: 'same-origin'}
      );

      if (!response.ok) {
        throw new Error('Не удалось загрузить команды турнира');
      }

      const teams = await response.json();

      if (current !== requestVersion) return;

      for (const [field, previous] of [
        [home, oldHome],
        [away, oldAway]
      ]) {
        field.replaceChildren(
          new Option('Выберите команду', '')
        );

        for (const team of teams) {
          field.add(new Option(team.name, String(team.id)));
        }

        field.value = [...field.options].some(
          o => o.value === previous
        ) ? previous : '';

        field.disabled = false;
        field.required = true;
      }

      if (teams.length < 2) {
        let alert = document.getElementById(
          'jliga-teams-info'
        );

        if (!alert) {
          alert = document.createElement('p');
          alert.id = 'jliga-teams-info';
          alert.className = 'text-danger small mt-2';
          tournament.insertAdjacentElement(
            'afterend',
            alert
          );
        }

        alert.textContent =
          'В турнир добавлено менее двух команд.';
      } else {
        document.getElementById(
          'jliga-teams-info'
        )?.remove();
      }

    } catch (error) {
      if (current !== requestVersion) return;

      for (const field of [home, away]) {
        field.replaceChildren(
          new Option('Нет участников', '')
        );
      }

      let alert = document.getElementById(
        'jliga-teams-info'
      );

      if (!alert) {
        alert = document.createElement('p');
        alert.id = 'jliga-teams-info';
        alert.className = 'text-danger small';
        tournament.insertAdjacentElement(
          'afterend',
          alert
        );
      }

      alert.textContent = error.message;
    }
  }

  tournament.addEventListener('change', updateTeams);

  form?.addEventListener('submit', e => {
    if (
      !home.value ||
      !away.value ||
      home.value === away.value
    ) {
      e.preventDefault();
      alert(
        'Выберите две разные команды из этого турнира.'
      );
    }
  });

  updateTeams();
})();
