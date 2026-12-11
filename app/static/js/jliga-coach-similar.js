
// JLIGA_2027_MATCH_SIMILAR_V1
(function () {
  'use strict';

  const timers = new WeakMap();
  const versions = new WeakMap();

  function getCard(input) {
    return input.closest('.player-card')
      || input.closest('[data-existing-id]')
      || input.closest('#playersContainer > *');
  }

  function makeInfo(card) {
    let info = card.querySelector(
      '.jliga-similar-info'
    );

    if (info) return info;

    info = document.createElement('div');
    info.className =
      'jliga-similar-info alert alert-warning mt-2 py-2 small d-none';

    const anchor = card.querySelector(
      '.existing-note'
    ) || card.querySelector('.player-search');

    if (anchor) {
      anchor.insertAdjacentElement(
        'afterend',
        info
      );
    } else {
      card.prepend(info);
    }

    return info;
  }

  async function check(card) {
    const first = card.querySelector(
      '.player-first'
    )?.value.trim();

    const last = card.querySelector(
      '.player-last'
    )?.value.trim();

    const birth = card.querySelector(
      '.player-birth'
    )?.value;

    const info = makeInfo(card);
    const version = (
      versions.get(card) || 0
    ) + 1;

    versions.set(card, version);

    const birthInput = card.querySelector(
      '.player-birth'
    );

    if (
      !first ||
      !last ||
      !birth ||
      card.dataset.existingId
    ) {
      info.classList.add('d-none');
      birthInput?.setCustomValidity('');
      return;
    }

    try {
      const params = new URLSearchParams({
        first_name: first,
        last_name: last,
        birth_date: birth
      });

      const found = await apiRequest(
        '/players/similar?' + params.toString()
      );

      if (
        versions.get(card) !== version ||
        !card.isConnected
      ) return;

      info.replaceChildren();
      birthInput?.setCustomValidity('');

      if (!found.length) {
        info.classList.add('d-none');
        return;
      }

      info.classList.remove('d-none');

      const title = document.createElement(
        'strong'
      );
      title.textContent =
        'Возможно, этот игрок уже есть в базе:';

      info.append(title);

      for (const player of found) {
        const button = document.createElement(
          'button'
        );
        button.type = 'button';
        button.className =
          'btn btn-sm btn-outline-dark d-block mt-2';

        button.textContent =
          player.last_name + ' '
          + player.first_name + ' · '
          + player.birth_date
          + ' (ID ' + player.id + ') — выбрать';

        button.onclick = () => {
          card.dataset.existingId = String(
            player.id
          );

          for (const [selector, value] of [
            ['.player-first', player.first_name],
            ['.player-last', player.last_name],
            ['.player-birth', player.birth_date],
            [
              '.player-position',
              player.position || ''
            ]
          ]) {
            const field = card.querySelector(
              selector
            );

            if (field) field.value = value;
          }

          if (player.photo_url) {
            const photo = card.querySelector(
              '.player-photo'
            );

            if (photo) {
              photo.value = player.photo_url;
            }
          }

          card.querySelectorAll(
            '.player-first,.player-last,.player-birth'
          ).forEach(el => {
            el.readOnly = true;
          });

          info.classList.add('d-none');
          birthInput?.setCustomValidity('');

          card.dispatchEvent(
            new Event('change', {
              bubbles: true
            })
          );
        };

        info.append(button);
      }

      if (found.some(p => p.strong)) {
        birthInput?.setCustomValidity(
          'Похожий игрок уже есть в базе — '
          + 'выберите его из списка.'
        );
      }

    } catch (error) {
      console.warn(
        'Поиск похожих игроков:',
        error
      );
    }
  }

  document.addEventListener('input', e => {
    if (!e.target.matches(
      '.player-first,.player-last,.player-birth'
    )) return;

    const card = getCard(e.target);
    if (!card) return;

    clearTimeout(timers.get(card));

    timers.set(
      card,
      setTimeout(() => check(card), 450)
    );
  });

  document.addEventListener('change', e => {
    if (!e.target.matches(
      '.player-first,.player-last,.player-birth'
    )) return;

    const card = getCard(e.target);

    if (card) check(card);
  });
})();
