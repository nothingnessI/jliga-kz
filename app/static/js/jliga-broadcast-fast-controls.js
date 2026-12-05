
/*
 * J-LIGA Broadcast Studio — fast/toggle graphics and on-demand weather.
 * Works with the existing Broadcast Session API; no migrations.
 * Include at the END of studio.html and overlay.html (after their scripts).
 */
(() => {
    "use strict";

    const WEATHER_TYPE = "MATCH_INFO";
    const WEATHER_TEMPLATE = "J_LIGA_ALMATY_WEATHER_V1";
    const ANIMATION_STYLE_ID = "jlFastBroadcastStyles";

    function injectStyles() {
        if (document.getElementById(ANIMATION_STYLE_ID)) return;

        const style = document.createElement("style");
        style.id = ANIMATION_STYLE_ID;
        style.textContent = `
            /* Время реакции сокращено, но анимации сохранены. */
            #graphic.g-event, #graphic.g-event.goal,
            #btEvent.bt-event-anim, #btEvent .bt-event-anim,
            #graphic.jl-tv-lineup, #graphic.jl-tv-graphic {
                animation-duration: .18s !important;
                animation-delay: 0s !important;
            }

            #graphic .event-symbol, #graphic .jl-tv-player,
            #graphic .jl-tv-player-row {
                animation-duration: .16s !important;
                animation-delay: 0s !important;
            }

            /* Погода по умолчанию выключена, включается только командой. */
            #weatherAlmaty {
                display: none !important;
            }

            #weatherAlmaty.jl-weather-on {
                display: flex !important;
                animation: jl-weather-in .18s ease-out both;
            }

            @keyframes jl-weather-in {
                from {
                    opacity: 0;
                    transform: translateY(-8px);
                }
                to {
                    opacity: 1;
                    transform: translateY(0);
                }
            }

            .jl-live-button {
                outline: 2px solid #c9f12d !important;
            }

            @media (prefers-reduced-motion: reduce) {
                #weatherAlmaty.jl-weather-on {
                    animation: none !important;
                }
            }
        `;

        document.head.appendChild(style);
    }

    function weatherPayload(payload) {
        return Boolean(
            payload &&
            typeof payload === "object" &&
            payload.template === WEATHER_TEMPLATE
        );
    }

    function isWeatherActive(s) {
        return Boolean(
            s &&
            s.active_graphic === WEATHER_TYPE &&
            weatherPayload(s.graphic_payload)
        );
    }

    function installOverlay() {
        const weather = document.getElementById("weatherAlmaty");

        if (!weather || typeof renderGraphic !== "function") {
            return;
        }

        injectStyles();

        const existingRender = renderGraphic;

        renderGraphic = function (...args) {
            let current;

            try {
                current =
                    typeof state === "object"
                        ? state
                        : null;
            } catch {
                current = null;
            }

            const visible =
                isWeatherActive(current) &&
                !(
                    typeof LAYER !== "undefined" &&
                    LAYER === "scoreboard"
                ) &&
                !(
                    new URLSearchParams(location.search).get("onair") === "1" &&
                    !current.is_active
                );

            weather.classList.toggle(
                "jl-weather-on",
                visible
            );

            if (visible) {
                // Не показываем обычный MATCH_INFO поверх погодной плашки.
                const graphic = document.getElementById("graphic");

                if (graphic) {
                    graphic.className = "graphic hidden";
                }

                return;
            }

            return existingRender.apply(this, args);
        };

        renderGraphic();
    }

    function installStudio() {
        if (
            typeof showGraphic !== "function" ||
            typeof api !== "function" ||
            typeof applyState !== "function" ||
            typeof BASE !== "string"
        ) {
            return;
        }

        injectStyles();

        let sending = false;

        const originalShowGraphic = showGraphic;

        function currentState() {
            try {
                return typeof state === "object"
                    ? state
                    : null;
            } catch {
                return null;
            }
        }

        function notify(message, error = false) {
            if (typeof statusMessage === "function") {
                statusMessage(message, error);
            } else if (error) {
                console.error(message);
            }
        }

        // Отправляем POST сразу. Состояние запрашиваем только
        // если его нет или при конфликте ревизии.
        async function fastCommand(action, payload = {}) {
            if (sending) {
                return false;
            }

            sending = true;

            try {
                let s = currentState();

                if (
                    !s ||
                    !Number.isInteger(Number(s.revision))
                ) {
                    s = await api(BASE);
                    applyState(s);
                }

                for (let attempt = 0; attempt < 2; attempt++) {
                    try {
                        const next = await api(
                            `${BASE}/commands`,
                            {
                                method: "POST",
                                headers: {
                                    "Content-Type": "application/json"
                                },
                                body: JSON.stringify({
                                    action,
                                    payload,
                                    expected_revision: Number(s.revision)
                                })
                            }
                        );

                        applyState(next);

                        return true;

                    } catch (error) {
                        if (
                            error.code !== 409 ||
                            attempt > 0
                        ) {
                            throw error;
                        }

                        s = await api(BASE);
                        applyState(s);
                    }
                }

                return false;

            } catch (error) {
                notify(
                    `Графика: ${error.message}`,
                    true
                );

                return false;

            } finally {
                sending = false;
                updateButtons();
            }
        }

        function sameGraphic(type, payload) {
            const s = currentState();

            if (
                !s ||
                s.active_graphic !== type
            ) {
                return false;
            }

            const shown = s.graphic_payload || {};

            // Повтор той же графики её скрывает.
            // Другое событие с тем же типом показывается нормально.
            return (
                JSON.stringify(shown) ===
                JSON.stringify(payload || {})
            );
        }

        function updateButtons() {
            const weatherButton = document.querySelector(
                '[data-graphic="weather"]'
            );

            const weatherActive = isWeatherActive(
                currentState()
            );

            if (weatherButton) {
                weatherButton.classList.toggle(
                    "jl-live-button",
                    weatherActive
                );

                weatherButton.setAttribute(
                    "aria-pressed",
                    String(weatherActive)
                );

                weatherButton.title = weatherActive
                    ? "Нажмите ещё раз, чтобы скрыть"
                    : "Показать погоду Алматы";
            }
        }

        // Существующие обработчики других график
        // продолжают вызывать showGraphic().
        showGraphic = async function (type, payload = {}) {
            if (
                !type ||
                !payload ||
                typeof payload !== "object" ||
                Array.isArray(payload)
            ) {
                return originalShowGraphic.apply(
                    this,
                    arguments
                );
            }

            const graphicType = String(type).toUpperCase();

            const hide = sameGraphic(
                graphicType,
                payload
            );

            if (!hide) {
                const typeInput = document.getElementById(
                    "graphicType"
                );

                const payloadInput = document.getElementById(
                    "graphicPayload"
                );

                if (typeInput) {
                    typeInput.value = graphicType;
                }

                if (payloadInput) {
                    payloadInput.value = JSON.stringify(
                        payload,
                        null,
                        2
                    );
                }
            }

            return fastCommand(
                hide ? "HIDE_GRAPHIC" : "SHOW_GRAPHIC",
                hide
                    ? {}
                    : {
                        graphic_type: graphicType,
                        payload
                    }
            );
        };

        const weatherButton = document.querySelector(
            '[data-graphic="weather"]'
        );

        if (weatherButton) {
            weatherButton.textContent = "☁ Погода Алматы";
            weatherButton.title = "Показать или скрыть погоду";

            // Не даём старому обработчику отправить
            // дополнительную неподдерживаемую команду WEATHER.
            weatherButton.addEventListener(
                "click",
                event => {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    event.stopPropagation();

                    showGraphic(
                        WEATHER_TYPE,
                        {
                            template: WEATHER_TEMPLATE
                        }
                    );
                },
                true
            );
        }

        // Ускоренная кнопка «Скрыть графику».
        document.querySelectorAll(
            '[data-action="HIDE_GRAPHIC"]'
        ).forEach(button => {
            button.addEventListener(
                "click",
                event => {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    event.stopPropagation();

                    fastCommand("HIDE_GRAPHIC");
                },
                true
            );
        });

        // Основное табло тоже переключается повторным нажатием.
        document.querySelectorAll(
            '[data-action="SHOW_SCOREBOARD"]'
        ).forEach(button => {
            button.addEventListener(
                "click",
                event => {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                    event.stopPropagation();

                    const visible = Boolean(
                        currentState()?.scoreboard_visible
                    );

                    fastCommand(
                        visible
                            ? "HIDE_SCOREBOARD"
                            : "SHOW_SCOREBOARD"
                    );
                },
                true
            );
        });

        // Сохраняем исходное обновление состояния.
        const prevApplyState = applyState;

        applyState = function (...args) {
            const result = prevApplyState.apply(
                this,
                args
            );

            updateButtons();
            return result;
        };

        updateButtons();
    }

    if (document.getElementById("weatherAlmaty")) {
        installOverlay();
    }

    if (document.querySelector('[data-graphic="weather"]')) {
        installStudio();
    }
})();
