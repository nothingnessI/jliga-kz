
/*
 * J-LIGA Broadcast Graphics Controls
 *
 * Расширяет существующий studio.html.
 * Не дублирует управление счётом и событиями.
 *
 * Все кнопки графики:
 * 1 нажатие — показать.
 * Повторное нажатие — скрыть.
 * Другая кнопка — заменить активную графику.
 */

(() => {
    "use strict";

    const match = location.pathname.match(
        /^\/broadcast\/studio\/(\d+)\/?$/
    );

    if (!match) return;

    const BASE =
        `/api/v1/broadcast/sessions/${Number(match[1])}`;

    const WEATHER_TEMPLATE =
        "J_LIGA_ALMATY_WEATHER_V1";

    const find = name =>
        document.querySelector(
            `[data-graphic="${name}"]`
        );

    const status = (message, error = false) => {
        const element = document.getElementById(
            "status"
        );

        if (!element) return;

        element.textContent = message;

        element.classList.toggle(
            "error",
            error
        );
    };


    // ===========================================
    // API
    // ===========================================

    async function api(url, options = {}) {
        const response = await fetch(
            url,
            {
                ...options,
                credentials: "same-origin",
                cache: "no-store",
                headers: {
                    Accept: "application/json",
                    ...(options.headers || {})
                }
            }
        );

        const data = await response.json()
            .catch(() => ({}));

        if (!response.ok) {
            const error = new Error(
                typeof data.detail === "string"
                    ? data.detail
                    : data.detail?.message ||
                      `HTTP ${response.status}`
            );

            error.code = response.status;

            throw error;
        }

        return data;
    }


    // ===========================================
    // GRAPHIC STATE
    // ===========================================

    let sending = false;

    const buttons = new Map();

    let lastState = null;


    function graphicKey(state) {
        if (
            !state ||
            !state.active_graphic ||
            state.active_graphic === "NONE"
        ) {
            return null;
        }

        const type = String(
            state.active_graphic
        ).toUpperCase();

        const payload =
            state.graphic_payload || {};

        if (
            typeof payload.__jliga_button === "string"
        ) {
            return payload.__jliga_button;
        }

        if (type === "LINEUP") {
            const side =
                payload.side === "away"
                    ? "away"
                    : "home";

            const page =
                Number(payload.page || 0);

            return page === 1
                ? `${side}_lineup_page2`
                : `${side}_lineup`;
        }

        if (type === "COACH") {
            return payload.side === "away"
                ? "away_coach"
                : "home_coach";
        }

        if (type === "MATCH_INFO") {
            if (
                payload.template === WEATHER_TEMPLATE
            ) {
                return "weather";
            }

            if (
                String(
                    payload.heading || ""
                ).toUpperCase() === "СОБЫТИЯ МАТЧА"
            ) {
                return "events";
            }

            return "match";
        }

        const mappings = {
            COMPARISON: "comparison",
            STANDINGS: "standings",
            VAR: "var",
            PENALTIES: "penalties"
        };

        return mappings[type] || null;
    }


    // ===========================================
    // ACTIVE BUTTONS
    // ===========================================

    function updateButtons(state) {
        lastState = state;

        const active = graphicKey(state);

        for (const [name, button] of buttons) {
            const selected = active === name;

            button.classList.toggle(
                "jliga-graphic-active",
                selected
            );

            button.setAttribute(
                "aria-pressed",
                String(selected)
            );

            button.title = selected
                ? "Повторное нажатие скроет графику"
                : "Показать в эфире";
        }
    }


    // ===========================================
    // SHOW / HIDE GRAPHIC
    // ===========================================

    async function show(
        graphic_type,
        payload = {},
        buttonKey = null,
        prepare = null
    ) {
        if (sending) return false;

        sending = true;

        try {
            for (
                let attempt = 0;
                attempt < 2;
                attempt++
            ) {
                const current = await api(BASE);

                updateButtons(current);

                const active = graphicKey(current);

                const shouldHide =
                    buttonKey !== null &&
                    active === buttonKey;

                let commandPayload = {};

                if (!shouldHide) {
                    if (typeof prepare === "function") {
                        const valid = await prepare();

                        if (!valid) {
                            return false;
                        }
                    }

                    commandPayload = {
                        graphic_type,

                        payload: {
                            ...payload,
                            __jliga_button: buttonKey
                        }
                    };
                }

                try {
                    const updated = await api(
                        `${BASE}/commands`,
                        {
                            method: "POST",

                            headers: {
                                "Content-Type":
                                    "application/json"
                            },

                            body: JSON.stringify({
                                action: shouldHide
                                    ? "HIDE_GRAPHIC"
                                    : "SHOW_GRAPHIC",

                                expected_revision:
                                    current.revision,

                                payload: commandPayload
                            })
                        }
                    );

                    updateButtons(updated);

                    status(
                        shouldHide
                            ? "Графика скрыта"
                            : `В эфире: ${graphic_type} · ревизия ${updated.revision}`
                    );

                    return true;

                } catch (error) {
                    if (
                        error.code !== 409 ||
                        attempt === 1
                    ) {
                        throw error;
                    }
                }
            }

        } catch (error) {
            status(
                `Графика: ${error.message}`,
                true
            );

        } finally {
            sending = false;
        }

        return false;
    }


    // ===========================================
    // PRESENTATION
    // ===========================================

    async function presentation() {
        return api(
            `${BASE}/presentation`
        );
    }


    // ===========================================
    // BUTTON HOOKS
    // ===========================================

    function hook(name, fn) {
        const button = find(name);

        if (!button) return;

        button.disabled = false;

        button.removeAttribute(
            "disabled"
        );

        buttons.set(name, button);

        button.onclick = fn;
    }


    // ===========================================
    // MATCH INFORMATION
    // ===========================================

    hook(
        "match",
        () => show(
            "MATCH_INFO",
            {},
            "match"
        )
    );


    // ===========================================
    // TEAM ROSTERS
    // ===========================================

    hook(
        "home_lineup",
        () => show(
            "LINEUP",
            {
                side: "home",
                page: 0
            },
            "home_lineup"
        )
    );


    hook(
        "away_lineup",
        () => show(
            "LINEUP",
            {
                side: "away",
                page: 0
            },
            "away_lineup"
        )
    );


    // ===========================================
    // COMPARISON
    // ===========================================

    hook(
        "comparison",
        () => show(
            "COMPARISON",
            {},
            "comparison"
        )
    );


    // ===========================================
    // VAR
    // ===========================================

    hook(
        "var",
        () => show(
            "VAR",
            {
                text: "ПРОВЕРКА VAR"
            },
            "var"
        )
    );


    // ===========================================
    // STANDINGS
    // ===========================================

    hook(
        "standings",
        () => show(
            "STANDINGS",
            {},
            "standings",
            async () => {
                const data = await presentation();

                if (
                    !Array.isArray(data.standings) ||
                    !data.standings.length
                ) {
                    status(
                        "Турнирная таблица ещё не рассчитана в БД",
                        true
                    );

                    return false;
                }

                return true;
            }
        )
    );


    // ===========================================
    // MATCH EVENTS
    // ===========================================

    hook(
        "events",
        async () => {
            try {
                const data = await presentation();

                const labels = {
                    goal: "ГОЛ",
                    own_goal: "АВТОГОЛ",
                    penalty_goal: "ПЕНАЛЬТИ",
                    yellow_card: "ЖК",
                    red_card: "КК",
                    substitution_in: "ВЫХОД",
                    substitution_out: "УХОД"
                };

                const lines = (data.events || [])
                    .slice(0, 12)
                    .map(event => {
                        const type =
                            labels[event.event_type] ||
                            event.event_type;

                        return (
                            `${event.minute}′ ${type}` +
                            ` · ${event.player_name || "—"}`
                        );
                    });

                await show(
                    "MATCH_INFO",
                    {
                        heading: "СОБЫТИЯ МАТЧА",
                        lines
                    },
                    "events",
                    () => {
                        if (!data.events?.length) {
                            status(
                                "Событий матча ещё нет",
                                true
                            );

                            return false;
                        }

                        return true;
                    }
                );

            } catch (error) {
                status(
                    error.message,
                    true
                );
            }
        }
    );


    // ===========================================
    // PENALTY SHOOTOUT
    // ===========================================

    hook(
        "penalties",
        () => show(
            "PENALTIES",
            {},
            "penalties",
            async () => {
                const data = await presentation();

                const match = data.match || {};

                if (
                    match.home_penalty == null ||
                    match.away_penalty == null
                ) {
                    status(
                        "Счёт серии пенальти не заполнен в матче",
                        true
                    );

                    return false;
                }

                return true;
            }
        )
    );


    // ===========================================
    // WEATHER
    // ===========================================

    hook(
        "weather",
        () => show(
            "MATCH_INFO",
            {
                template: WEATHER_TEMPLATE
            },
            "weather"
        )
    );


    // ===========================================
    // EXTRA GRAPHICS BUTTONS
    // ===========================================

    const grid = find("away_lineup")
        ?.closest(".grid2");

    if (grid) {
        const add = (
            name,
            title,
            handler
        ) => {
            let button = find(name);

            if (!button) {
                button = document.createElement(
                    "button"
                );

                button.className = "btn";
                button.type = "button";
                button.dataset.graphic = name;

                grid.append(button);
            }

            button.textContent = title;

            hook(
                name,
                handler
            );
        };


        add(
            "home_coach",
            "Тренер HOME",
            () => show(
                "COACH",
                {
                    side: "home"
                },
                "home_coach"
            )
        );


        add(
            "away_coach",
            "Тренер AWAY",
            () => show(
                "COACH",
                {
                    side: "away"
                },
                "away_coach"
            )
        );


        add(
            "home_lineup_page2",
            "Заявка HOME · стр. 2",
            () => show(
                "LINEUP",
                {
                    side: "home",
                    page: 1
                },
                "home_lineup_page2"
            )
        );


        add(
            "away_lineup_page2",
            "Заявка AWAY · стр. 2",
            () => show(
                "LINEUP",
                {
                    side: "away",
                    page: 1
                },
                "away_lineup_page2"
            )
        );
    }


    // ===========================================
    // ACTIVE BUTTON STYLES
    // ===========================================

    const style = document.createElement(
        "style"
    );

    style.textContent = `
        .jliga-graphic-active {
            background: #34492e !important;
            border-color: #c9f12d !important;
            outline: 2px solid #c9f12d;
            outline-offset: 1px;
            color: #e6ffa8 !important;
        }
    `;

    document.head.append(style);


    // ===========================================
    // STATE SYNCHRONIZATION
    // ===========================================

    async function syncState() {
        if (sending || document.hidden) {
            return;
        }

        try {
            const current = await api(BASE);

            updateButtons(current);

        } catch (error) {
            console.warn(
                "Не удалось синхронизировать графику:",
                error
            );
        }
    }


    syncState();

    setInterval(
        syncState,
        3000
    );

})();
