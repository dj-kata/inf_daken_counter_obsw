// Used only by the desktop overlay. OBS pages keep their normal layout.
(() => {
    const content = document.getElementById('all');
    if (!content) return;
    const requestedTextScale = Number(new URLSearchParams(location.search).get('overlay_text_scale'));
    const textScale = Number.isFinite(requestedTextScale) && requestedTextScale > 0
        ? requestedTextScale : 1;
    const isTodayResults = Boolean(document.getElementById('results-tbody'));
    const compactTodayResults = isTodayResults && textScale > 1;
    const sizedHistoryRows = !isTodayResults && textScale > 1;
    const contentWidth = isTodayResults
        ? Math.round(1600 / (compactTodayResults ? textScale : 1))
        : 1900;
    if (compactTodayResults) document.documentElement.classList.add('game-overlay-compact');
    if (sizedHistoryRows) document.documentElement.classList.add('game-overlay-history-rows');
    const style = document.createElement('style');
    style.textContent = `
        html, body { background: transparent !important; overflow: hidden !important; }
        body { margin: 0 !important; padding: 0 !important; }
        #all { width: ${contentWidth}px; max-width: none; margin: 0; transform-origin: top left; }
        .game-overlay-compact .results-table { table-layout: fixed !important; }
        .game-overlay-compact .results-table td {
            padding-left: 6px !important; padding-right: 6px !important;
            overflow: hidden !important; text-overflow: ellipsis !important;
        }
        .game-overlay-compact .results-table td.col-level { width: 12% !important; }
        .game-overlay-compact .results-table td.col-level .normal-level-display {
            display: none !important;
        }
        .game-overlay-compact .results-table td.col-level .overlay-official-level {
            display: inline !important;
        }
        .game-overlay-compact .results-table td.col-lamp { width: 3% !important; }
        .game-overlay-compact .results-table td.col-title {
            width: 32% !important; max-width: none !important;
        }
        .game-overlay-compact .results-table td.col-score { width: 15% !important; }
        .game-overlay-compact .results-table td.col-rank { width: 14% !important; }
        .game-overlay-compact .results-table td.col-bpi { display: none !important; }
        .game-overlay-compact .results-table td.col-option { width: 24% !important; }
        .game-overlay-compact .lane-option-original { display: inline !important; }
        .game-overlay-compact .lane-option-numbers { display: none !important; }
        .game-overlay-compact .option-text {
            display: block !important; overflow: hidden !important; text-overflow: ellipsis !important;
        }
        .game-overlay-history-rows #result { table-layout: fixed !important; }
        .game-overlay-history-rows #result td {
            overflow: visible !important; text-overflow: clip !important;
            font-size: ${24 * textScale}px !important;
        }
        .game-overlay-history-rows #result td:nth-child(1) {
            width: ${200 * textScale}px !important;
        }
        .game-overlay-history-rows #result td:nth-child(2) {
            width: ${40 * textScale}px !important;
        }
        .game-overlay-history-rows #result td:nth-child(3) {
            width: ${180 * textScale}px !important;
            font-size: ${28 * textScale}px !important;
        }
        .game-overlay-history-rows #result td:nth-child(4) {
            width: ${200 * textScale}px !important;
            font-size: ${26 * textScale}px !important;
        }
        .game-overlay-history-rows #result td:nth-child(5) {
            font-size: ${22 * textScale}px !important;
        }
        .game-overlay-history-rows #result .option-text {
            display: block !important; overflow: visible !important; text-overflow: clip !important;
        }
    `;
    document.head.appendChild(style);
    let pending = false;
    function fit() {
        if (pending) return;
        pending = true;
        requestAnimationFrame(() => {
            pending = false;
            const fitScale = Math.min(innerWidth / Math.max(content.offsetWidth, content.scrollWidth),
                                      innerHeight / Math.max(1, content.offsetHeight, content.scrollHeight), 1);
            const keepOuterScale = compactTodayResults || sizedHistoryRows;
            const scale = Math.min(fitScale * (keepOuterScale ? 1 : textScale), 1);
            content.style.transform = `scale(${scale})`;
        });
    }
    new MutationObserver(fit).observe(content, {childList: true, subtree: true, characterData: true});
    new ResizeObserver(fit).observe(content);
    window.addEventListener('resize', fit);
    if (document.fonts) document.fonts.ready.then(fit);
    fit();
})();
