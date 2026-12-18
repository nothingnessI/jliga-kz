
/*
 * J-LIGA — STARTING LINEUPS
 *
 * Дополнение к существующей Broadcast Studio.
 *
 * Не изменяет:
 * - существующие обработчики голов и карточек;
 * - официальный счёт;
 * - модели PostgreSQL;
 * - маршруты FastAPI;
 * - WebSocket;
 * - управление часами.
 *
 * Работает через существующую команду SHOW_GRAPHIC
 * с типом LINEUP.
 */

(() => {
    "use strict";

    const TEMPLATE = "J_LIGA_STARTING_XI_V1";
    const SIDES = ["home", "away"];
    const MIN_PLAYERS = 5;
    const MAX_PLAYERS = 11;

    const css = `
        .jl-lineup-tools {
            margin: 14px 0 17px;
            padding: 17px;
            border: 1px solid #52677d;
            border-radius: 12px;
            background: linear-gradient(135deg, #1b2c43, #252525);
            color: #ffffff;
        }

        .jl-lineup-heading {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 12px;
            margin-bottom: 14px;
        }

        .jl-lineup-heading strong {
            color: #d2f678;
            font-size: 15px;
            letter-spacing: .6px;
        }

        .jl-lineup-heading span {
            font-size: 12px;
            color: #becada;
        }

        .jl-lineup-controls {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 10px;
        }

        .jl-lineup-format {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            font-size: 12px;
            font-weight: 700;
        }

        .jl-lineup-format select {
            padding: 10px;
            color: white;
            border: 1px solid #64748b;
            border-radius: 7px;
            background: #152338;
        }

        .jl-lineup-count {
            font-size: 14px;
            font-weight: 900;
            color: #d2f678;
        }

        .jl-lineup-tools button {
            min-height: 40px;
        }

        .jl-lineup-tools .jl-show {
            background: #c9f12d;
            color: #132139;
            border: 1px solid #c9f12d;
            font-weight: 900;
        }

        .jl-lineup-tools .jl-show:disabled {
            opacity: .45;
            cursor: not-allowed;
        }

        .jl-lineup-tools .jl-reset {
            background: #48505b;
            color: #fff;
            border: 1px solid #606976;
        }

        .jl-lineup-message {
            margin-top: 12px;
            color: #bfccdd;
            font-size: 12px;
            line-height: 1.5;
        }

        #rosterSection .player.jl-starter {
            background: #254430;
            border-left: 3px solid #c9f12d;
        }

        #rosterSection .player-name {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
        }

        .jl-starter-label {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 5px 9px;
            border: 1px solid #718292;
            border-radius: 6px;
            background: #172638;
            color: white;
            font-size: 11px;
            cursor: pointer;
            white-space: nowrap;
        }

        .jl-starter-label input {
            width: 17px;
            height: 17px;
            margin: 0;
            accent-color: #c9f12d;
            cursor: pointer;
        }

        /* Оверлей имеет расчётное разрешение 1920x1080. */

        #graphic.jl-tv-lineup {
            position: absolute !important;
            top: 112px !important;
            left: 210px !important;
            bottom: auto !important;
            width: 1500px !important;
            max-width: none !important;
            z-index: 20 !important;
            color: #ffffff;
            filter: drop-shadow(0 16px 30px #0009);
            font-family: Arial, sans-serif;
            animation: jl-lineup-appear .6s ease-out both;
        }

        .jl-tv-frame {
            overflow: hidden;
            border: 1px solid #637f9a;
            border-radius: 17px;
            background: linear-gradient(
                135deg,
                #162d4c,
                #07182d 75%,
                #142c4b
            );
        }

        .jl-tv-header {
            min-height: 95px;
            display: flex;
            align-items: center;
            border-bottom: 3px solid #c9f12d;
            background: #102744;
        }

        .jl-tv-brand {
            align-self: stretch;
            width: 190px;
            flex: none;
            display: grid;
            place-items: center;
            background: #c9f12d;
            color: #11243c;
            font-size: 33px;
            font-weight: 1000;
        }

        .jl-tv-title {
            padding: 16px 30px;
        }

        .jl-tv-title h1 {
            margin: 0;
            color: white;
            font-size: 32px;
            font-weight: 950;
            letter-spacing: 1px;
        }

        .jl-tv-title p {
            margin: 7px 0 0;
            font-size: 15px;
            font-weight: 800;
            letter-spacing: 1px;
            color: #c9f12d;
        }

        .jl-tv-columns {
            display: grid;
            grid-template-columns: minmax(0, 1fr) 90px minmax(0, 1fr);
            gap: 0;
            padding: 23px 27px 30px;
        }

        .jl-tv-team {
            min-width: 0;
        }

        .jl-tv-team-header {
            height: 105px;
            display: flex;
            align-items: center;
            gap: 17px;
            padding: 12px 18px;
            background: #ffffff16;
            border-bottom: 3px solid #c9f12d;
        }

        .jl-tv-team.away .jl-tv-team-header {
            flex-direction: row-reverse;
            text-align: right;
        }

        .jl-tv-crest-box {
            height: 79px;
            width: 79px;
            flex: none;
            display: grid;
            place-items: center;
            padding: 8px;
            border-radius: 12px;
            background: #ffffff;
        }

        .jl-tv-crest-box img {
            width: 100%;
            height: 100%;
            object-fit: contain;
        }

        .jl-tv-crest-placeholder {
            color: #11243c;
            font-size: 35px;
        }

        .jl-tv-team-heading {
            min-width: 0;
        }

        .jl-tv-team-heading small {
            color: #c9f12d;
            font-size: 13px;
            font-weight: 900;
            letter-spacing: 1px;
        }

        .jl-tv-team-heading h2 {
            margin: 7px 0 0;
            color: white;
            font-size: 30px;
            font-weight: 950;
            line-height: 1.1;
            overflow-wrap: anywhere;
        }

        .jl-tv-versus {
            align-self: start;
            justify-self: center;
            margin-top: 32px;
            width: 71px;
            height: 71px;
            border: 2px solid #c9f12d;
            border-radius: 50%;
            display: grid;
            place-items: center;
            background: #07182d;
            color: #c9f12d;
            font-size: 24px;
            font-weight: 950;
        }

        .jl-tv-players {
            display: flex;
            flex-direction: column;
            gap: 4px;
            margin-top: 12px;
        }

        .jl-tv-player {
            min-height: 43px;
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 6px 12px;
            background: #ffffff19;
            border-left: 4px solid #c9f12d;
            animation: jl-player-appear .35s ease both;
            animation-delay: var(--jl-delay, 0ms);
        }

        .jl-tv-team.away .jl-tv-player {
            flex-direction: row-reverse;
            text-align: right;
            border-left: none;
            border-right: 4px solid #c9f12d;
        }

        /* JLIGA_LINEUP_PHOTOS_JS_V2 */

        .jl-tv-player-photo {
            width: 39px;
            height: 39px;
            flex: 0 0 39px;
            object-fit: cover;
            object-position: center 22%;
            border-radius: 8px;
            border: 1px solid #c9f12d99;
            background: #142944;
        }

        .jl-tv-player-photo-fallback {
            display: grid;
            place-items: center;
            font-size: 19px;
            color: #c9f12d;
            font-weight: 900;
        }

        .jl-tv-player-number {
            width: 37px;
            min-width: 37px;
            min-height: 31px;
            display: grid;
            place-items: center;
            border-radius: 5px;
            background: #c9f12d;
            color: #11243c;
            font-size: 19px;
            font-weight: 950;
        }

        .jl-tv-player-name {
            min-width: 0;
            flex: 1;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            font-size: 20px;
            font-weight: 850;
        }

        .jl-tv-captain {
            background: white;
            color: #11243c;
            border-radius: 4px;
            padding: 4px 7px;
            font-size: 13px;
            font-weight: 950;
        }

        .jl-tv-team-footer {
            padding: 12px 0 0;
            text-align: center;
            color: #c9f12d;
            font-size: 13px;
            font-weight: 850;
            letter-spacing: .7px;
        }

        .jl-tv-empty {
            padding: 30px 15px;
            text-align: center;
            color: #b5c3d4;
        }

        @keyframes jl-lineup-appear {
            from {
                opacity: 0;
                transform: translateY(35px) scale(.97);
            }
            to {
                opacity: 1;
                transform: none;
            }
        }

        @keyframes jl-player-appear {
            from {
                opacity: 0;
                transform: translateY(12px);
            }
            to {
                opacity: 1;
                transform: none;
            }
        }

        @media (max-width: 740px) {
            .jl-lineup-tools .jl-show {
                width: 100%;
            }
        }

        @media (prefers-reduced-motion: reduce) {
            #graphic.jl-tv-lineup,
            .jl-tv-player {
                animation: none !important;
            }
        }
    `;

    function installStyles() {
        if (document.getElementById("jlStartingLineupsStyle")) {
            return;
        }

        const style = document.createElement("style");
        style.id = "jlStartingLineupsStyle";
        style.textContent = css;
        document.head.append(style);
    }

    function element(tag, className, text) {
        const node = document.createElement(tag);

        if (className) {
            node.className = className;
        }

        if (text !== undefined && text !== null) {
            node.textContent = String(text);
        }

        return node;
    }

    function safeLogo(src, name) {
        const holder = element("div", "jl-tv-crest-box");

        if (typeof src === "string" && src.trim()) {
            try {
                const url = new URL(src, location.origin);

                if (
                    url.protocol === "https:" ||
                    url.protocol === "http:"
                ) {
                    const image = element("img");

                    image.alt = `Эмблема ${name}`;
                    image.src = url.href;

                    image.onerror = () => {
                        holder.replaceChildren(
                            element(
                                "span",
                                "jl-tv-crest-placeholder",
                                "⚽"
                            )
                        );
                    };

                    holder.append(image);
                    return holder;
                }
            } catch {
                // Используем резервный значок.
            }
        }

        holder.append(
            element(
                "span",
                "jl-tv-crest-placeholder",
                "⚽"
            )
        );

        return holder;
    }


    // JLIGA_LINEUP_PHOTOS_JS_V2

    function jligaPlayerPortrait(player) {
        const fallback = () => element(
            "span",
            "jl-tv-player-photo jl-tv-player-photo-fallback",
            "♙"
        );

        const raw = typeof player.photo_url === "string"
            ? player.photo_url.trim()
            : "";

        if (!raw) return fallback();

        try {
            const url = new URL(
                raw,
                window.location.origin
            );

            if (!["http:", "https:"].includes(url.protocol)) {
                return fallback();
            }

            const img = element(
                "img",
                "jl-tv-player-photo"
            );

            img.alt = "Фото: " + (player.name || "Игрок");
            img.loading = "eager";
            img.src = url.href;

            img.addEventListener(
                "error",
                () => img.replaceWith(fallback()),
                {once: true}
            );

            return img;

        } catch (_) {
            return fallback();
        }
    }

    function renderTeam(team, side) {
        const result = element(
            "section",
            `jl-tv-team ${side}`
        );

        const header = element(
            "header",
            "jl-tv-team-header"
        );

        const teamName = team.name || (
            side === "home" ? "Хозяева" : "Гости"
        );

        const heading = element(
            "div",
            "jl-tv-team-heading"
        );

        heading.append(
            element(
                "small",
                "",
                side === "home" ? "ХОЗЯЕВА" : "ГОСТИ"
            ),
            element("h2", "", teamName)
        );

        header.append(
            safeLogo(team.logo_url, teamName),
            heading
        );

        result.append(header);

        const list = element("div", "jl-tv-players");

        const players = Array.isArray(team.players)
            ? team.players
            : [];

        if (!players.length) {
            list.append(
                element(
                    "div",
                    "jl-tv-empty",
                    "Стартовый состав не выбран"
                )
            );
        }

        players.forEach((player, index) => {
            const row = element(
                "div",
                "jl-tv-player"
            );

            row.style.setProperty(
                "--jl-delay",
                `${Math.min(index * 55, 600)}ms`
            );

            row.append(
                element(
                    "span",
                    "jl-tv-player-number",
                    player.number ?? "—"
                ),
                jligaPlayerPortrait(player),
                element(
                    "span",
                    "jl-tv-player-name",
                    player.name || "Игрок"
                )
            );

            if (player.captain) {
                row.append(
                    element(
                        "span",
                        "jl-tv-captain",
                        "К"
                    )
                );
            }

            list.append(row);
        });

        result.append(
            list,
            element(
                "div",
                "jl-tv-team-footer",
                `В ОСНОВНОМ СОСТАВЕ: ${players.length}`
            )
        );

        return result;
    }

    function installOverlay() {
        if (typeof showRoster !== "function") {
            return;
        }

        const previousShowRoster = showRoster;

        showRoster = function (payload, kind) {
            if (
                kind !== "LINEUP" ||
                !payload ||
                payload.template !== TEMPLATE
            ) {
                return previousShowRoster.apply(
                    this,
                    arguments
                );
            }

            const target = document.getElementById(
                "graphic"
            );

            if (!target) {
                return previousShowRoster.apply(
                    this,
                    arguments
                );
            }

            target.className = "graphic jl-tv-lineup";
            target.replaceChildren();

            const frame = element(
                "div",
                "jl-tv-frame"
            );

            const header = element(
                "header",
                "jl-tv-header"
            );

            header.append(
                element(
                    "div",
                    "jl-tv-brand",
                    "J-LIGA"
                )
            );

            const title = element(
                "div",
                "jl-tv-title"
            );

            title.append(
                element(
                    "h1",
                    "",
                    "СТАРТОВЫЕ СОСТАВЫ"
                ),
                element(
                    "p",
                    "",
                    `${payload.format || 11} × ${payload.format || 11} · СОСТАВЫ КОМАНД`
                )
            );

            header.append(title);
            frame.append(header);

            const body = element(
                "div",
                "jl-tv-columns"
            );

            body.append(
                renderTeam(
                    payload.home || {},
                    "home"
                ),
                element(
                    "div",
                    "jl-tv-versus",
                    "VS"
                ),
                renderTeam(
                    payload.away || {},
                    "away"
                )
            );

            frame.append(body);
            target.append(frame);
        };
    }

    function installStudio() {
        if (
            typeof renderRoster !== "function" ||
            typeof showGraphic !== "function"
        ) {
            return;
        }

        const section = document.getElementById(
            "rosterSection"
        );

        if (!section) {
            return;
        }

        const oldRenderRoster = renderRoster;

        const storagePrefix =
            "jliga:starting-lineup:v2:";

        let activeMatchId = null;

        let starters = {
            home: [],
            away: []
        };

        let limit = 11;
        let busy = false;

        const tools = element(
            "section",
            "jl-lineup-tools"
        );

        tools.innerHTML = `
            <div class="jl-lineup-heading">
                <strong>⚽ СТАРТОВЫЕ СОСТАВЫ</strong>
                <span>Отметьте игроков галочками ниже</span>
            </div>

            <div class="jl-lineup-controls">
                <label class="jl-lineup-format">
                    Формат матча

                    <select id="jlStartingFormat">
                        <option value="5">5 × 5</option>
                        <option value="6">6 × 6</option>
                        <option value="7">7 × 7</option>
                        <option value="8">8 × 8</option>
                        <option value="9">9 × 9</option>
                        <option value="10">10 × 10</option>
                        <option value="11" selected>11 × 11</option>
                    </select>
                </label>

                <span
                    id="jlStartingCounts"
                    class="jl-lineup-count"
                >0/11 · 0/11</span>

                <button
                    id="jlStartingShow"
                    class="btn jl-show"
                    type="button"
                    disabled
                >
                    ▶ Показать составы
                </button>

                <button
                    id="jlStartingClear"
                    class="btn jl-reset"
                    type="button"
                >
                    Снять галочки
                </button>
            </div>

            <div
                id="jlStartingStatus"
                class="jl-lineup-message"
                role="status"
            >
                Выбор сохраняется в этом браузере отдельно для каждого матча.
            </div>
        `;

        const existingTools = section.querySelector(
            ".roster-tools"
        );

        if (existingTools) {
            existingTools.insertAdjacentElement(
                "afterend",
                tools
            );
        } else {
            section.prepend(tools);
        }

        const formatInput = tools.querySelector(
            "#jlStartingFormat"
        );

        const counters = tools.querySelector(
            "#jlStartingCounts"
        );

        const showButton = tools.querySelector(
            "#jlStartingShow"
        );

        const clearButton = tools.querySelector(
            "#jlStartingClear"
        );

        const message = tools.querySelector(
            "#jlStartingStatus"
        );

        function currentRoster() {
            try {
                return typeof roster === "object"
                    ? roster
                    : null;
            } catch {
                return null;
            }
        }

        function currentState() {
            try {
                return typeof state === "object"
                    ? state
                    : null;
            } catch {
                return null;
            }
        }

        function playerKey(player) {
            if (
                player.id !== undefined &&
                player.id !== null
            ) {
                return `id:${player.id}`;
            }

            return [
                "person",
                player.number ?? "",
                player.name ?? ""
            ].join(":");
        }

        function playersFor(side) {
            const players = currentRoster()?.[side]?.players;

            return Array.isArray(players)
                ? players
                : [];
        }

        function saveSelection() {
            if (!activeMatchId) {
                return;
            }

            try {
                localStorage.setItem(
                    storagePrefix + activeMatchId,
                    JSON.stringify({
                        starters,
                        limit
                    })
                );
            } catch {
                message.textContent =
                    "Не удалось сохранить выбор в браузере.";
            }
        }

        function loadSelection(matchId) {
            if (matchId === activeMatchId) {
                return;
            }

            activeMatchId = matchId;

            starters = {
                home: [],
                away: []
            };

            limit = 11;

            try {
                const raw = localStorage.getItem(
                    storagePrefix + matchId
                );

                const saved = raw
                    ? JSON.parse(raw)
                    : {};

                if (
                    Number.isInteger(saved.limit) &&
                    saved.limit >= MIN_PLAYERS &&
                    saved.limit <= MAX_PLAYERS
                ) {
                    limit = saved.limit;
                }

                for (const side of SIDES) {
                    const values = saved.starters?.[side];

                    if (Array.isArray(values)) {
                        starters[side] = values.filter(
                            item => typeof item === "string"
                        );
                    }
                }
            } catch {
                // Старые или повреждённые данные
                // не препятствуют работе панели.
            }

            formatInput.value = String(limit);
        }

        function updateCounters() {
            const home = starters.home.length;
            const away = starters.away.length;

            counters.textContent =
                `${home}/${limit} · ${away}/${limit}`;

            showButton.disabled =
                busy ||
                !activeMatchId ||
                home !== limit ||
                away !== limit;
        }

        function refreshCheckboxes() {
            const data = currentRoster();

            if (
                !data ||
                data.match_id === undefined ||
                data.match_id === null
            ) {
                return;
            }

            loadSelection(String(data.match_id));

            for (const side of SIDES) {
                const container = document.getElementById(
                    side === "home"
                        ? "homeRoster"
                        : "awayRoster"
                );

                if (!container) {
                    continue;
                }

                const players = playersFor(side);

                const valid = new Set(
                    players.map(playerKey)
                );

                starters[side] = starters[side]
                    .filter(key => valid.has(key))
                    .slice(0, limit);

                const rows = container.querySelectorAll(
                    ".player"
                );

                rows.forEach((row, index) => {
                    const player = players[index];

                    if (!player) {
                        return;
                    }

                    const nameElement = row.querySelector(
                        ".player-name"
                    );

                    if (!nameElement) {
                        return;
                    }

                    const key = playerKey(player);

                    const chosen = starters[side].includes(
                        key
                    );

                    row.classList.toggle(
                        "jl-starter",
                        chosen
                    );

                    const label = element(
                        "label",
                        "jl-starter-label"
                    );

                    const check = document.createElement(
                        "input"
                    );

                    check.type = "checkbox";
                    check.checked = chosen;

                    check.setAttribute(
                        "aria-label",
                        `Основной состав: ${player.name || "Игрок"}`
                    );

                    label.append(
                        check,
                        element("span", "", "Основа")
                    );

                    nameElement.prepend(label);

                    check.addEventListener("change", () => {
                        if (check.checked) {
                            if (
                                starters[side].length >= limit
                            ) {
                                check.checked = false;

                                message.textContent =
                                    `Разрешено не более ${limit} ` +
                                    "игроков в основе.";

                                return;
                            }

                            starters[side].push(key);
                        } else {
                            starters[side] = starters[side]
                                .filter(item => item !== key);
                        }

                        row.classList.toggle(
                            "jl-starter",
                            check.checked
                        );

                        saveSelection();
                        updateCounters();

                        message.textContent =
                            "Состав сохранён для этого матча.";
                    });
                });
            }

            saveSelection();
            updateCounters();
        }

        renderRoster = function (...args) {
            const result = oldRenderRoster.apply(
                this,
                args
            );

            refreshCheckboxes();

            return result;
        };

        formatInput.addEventListener(
            "change",
            () => {
                const next = Number(formatInput.value);

                if (
                    !Number.isInteger(next) ||
                    next < MIN_PLAYERS ||
                    next > MAX_PLAYERS
                ) {
                    return;
                }

                limit = next;

                for (const side of SIDES) {
                    starters[side] = starters[side].slice(
                        0,
                        limit
                    );
                }

                saveSelection();
                renderRoster();
            }
        );

        clearButton.addEventListener(
            "click",
            () => {
                starters = {
                    home: [],
                    away: []
                };

                saveSelection();
                renderRoster();

                message.textContent =
                    "Основные составы очищены.";
            }
        );

        function buildTeam(side) {
            const data = currentRoster();
            const team = data?.[side] || {};

            const chosen = new Set(
                starters[side]
            );

            const s = currentState();

            const logoFromState = side === "home"
                ? s?.home_team_logo_url
                : s?.away_team_logo_url;

            return {
                id: team.id ?? null,
                name: team.name || (
                    side === "home"
                        ? "Хозяева"
                        : "Гости"
                ),
                logo_url:
                    team.logo_url ||
                    team.logo ||
                    logoFromState ||
                    "",
                players: playersFor(side)
                    .filter(player => chosen.has(
                        playerKey(player)
                    ))
                    .map(player => ({
                        id: player.id ?? null,
                        name: player.name || "Игрок",
                        number: player.number ?? null,
                        captain: Boolean(player.captain),
                        position: player.position || "",
                        photo_url: player.photo_url || ""
                    }))
            };
        }

        showButton.addEventListener(
            "click",
            async () => {
                if (
                    busy ||
                    showButton.disabled
                ) {
                    return;
                }

                const data = currentRoster();

                if (
                    !data ||
                    String(data.match_id) !== activeMatchId
                ) {
                    message.textContent =
                        "Обновите заявки команд.";
                    return;
                }

                busy = true;
                updateCounters();

                message.textContent =
                    "Отправка составов в эфир...";

                try {
                    const success = await showGraphic(
                        "LINEUP",
                        {
                            template: TEMPLATE,
                            match_id: data.match_id,
                            mode: "both",
                            format: limit,
                            home: buildTeam("home"),
                            away: buildTeam("away")
                        }
                    );

                    message.textContent = success
                        ? "Составы отправлены в эфир. " +
                          "Для скрытия используйте " +
                          "«Скрыть графику»."
                        : "Команда не выполнена. " +
                          "Проверьте состояние трансляции.";
                } catch (error) {
                    message.textContent =
                        `Ошибка: ${error.message}`;
                } finally {
                    busy = false;
                    updateCounters();
                }
            }
        );

        if (currentRoster()) {
            renderRoster();
        }
    }

    installStyles();

    if (document.getElementById("rosterSection")) {
        installStudio();
    }

    if (document.getElementById("graphic")) {
        installOverlay();
    }
})();
