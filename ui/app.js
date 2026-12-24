/**
 * AS Code — Minimal UI Application Logic
 * Vanilla JS only, zero framework overhead.
 * Handles SSE streaming, state management, basic rendering, and telemetry.
 */

document.addEventListener('DOMContentLoaded', () => {
    // ── DOM Elements ──────────────────────────────────────────
    const elements = {
        messageInput: document.getElementById('messageInput'),
        sendBtn: document.getElementById('sendBtn'),
        stopBtn: document.getElementById('stopBtn'),
        clearBtn: document.getElementById('clearBtn'),
        messagesContainer: document.getElementById('messagesContainer'),
        welcomeScreen: document.getElementById('welcomeScreen'),
        modelSelect: document.getElementById('modelSelect'),
        quickModelSelect: document.getElementById('quickModelSelect'),
        profileSelect: document.getElementById('profileSelect'),
        quickProfileSelect: document.getElementById('quickProfileSelect'),
        effortSelect: document.getElementById('effortSelect'),
        presetSelect: document.getElementById('presetSelect'),
        temperatureSlider: document.getElementById('temperatureSlider'),
        tempValue: document.getElementById('tempValue'),
        maxTokensInput: document.getElementById('maxTokensInput'),
        statusIndicator: document.getElementById('statusIndicator'),
        routingIndicator: document.getElementById('routingIndicator'),
        toggleSettings: document.getElementById('toggleSettings'),
        settingsPanel: document.getElementById('settingsPanel'),
        toggleTelemetry: document.getElementById('toggleTelemetry'),
        telemetryBar: document.getElementById('telemetryBar'),

        // Telemetry values
        telMode: document.getElementById('telMode'),
        telRam: document.getElementById('telRam'),
        telVram: document.getElementById('telVram'),
        telTps: document.getElementById('telTps'),
        telTtft: document.getElementById('telTtft'),
        telTokens: document.getElementById('telTokens'),
        telModel: document.getElementById('telModel'),
        telProvider: document.getElementById('telProvider'),
    };

    // ── State ─────────────────────────────────────────────────
    let state = {
        isGenerating: false,
        chatHistory: [], // Array of { role, content }
        abortController: null,
        currentRequestId: null,
        statusPollInterval: null
    };

    // ── Event Listeners ───────────────────────────────────────

    // Input & Send
    elements.sendBtn.addEventListener('click', handleSend);
    elements.messageInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            handleSend();
        }
    });

    // Auto-resize textarea
    elements.messageInput.addEventListener('input', function () {
        this.style.height = 'auto';
        this.style.height = (this.scrollHeight) + 'px';
        if (this.value === '') {
            this.style.height = 'auto';
        }
    });

    // Welcome screen chips
    document.querySelectorAll('.welcome-chip').forEach(chip => {
        chip.addEventListener('click', () => {
            elements.messageInput.value = chip.dataset.prompt;
            elements.messageInput.style.height = 'auto';
            handleSend();
        });
    });

    // Actions
    elements.stopBtn.addEventListener('click', stopGeneration);
    elements.clearBtn.addEventListener('click', clearChat);

    // Toggles
    elements.toggleSettings.addEventListener('click', () => {
        elements.settingsPanel.classList.toggle('hidden');
        elements.toggleSettings.classList.toggle('active');
    });

    elements.toggleTelemetry.addEventListener('click', () => {
        elements.telemetryBar.classList.toggle('hidden');
        elements.toggleTelemetry.classList.toggle('active');
    });

    async function loadDynamicModelCatalog() {
        try {
            const res = await fetch('/v1/models');
            if (!res.ok) return;
            const json = await res.json();
            const list = Array.isArray(json.data) ? json.data : [];
            if (!list.length) return;
            [elements.modelSelect, elements.quickModelSelect].forEach((sel) => {
                if (!sel) return;
                const prev = sel.value;
                sel.innerHTML = '';
                list.forEach((m) => {
                    const opt = document.createElement('option');
                    opt.value = m.id;
                    const ctx = m.context_size ? ` · ${m.context_size} ctx` : '';
                    const prov = m.provider ? ` (${m.provider}${ctx})` : '';
                    opt.textContent = `${m.id}${prov}`;
                    sel.appendChild(opt);
                });
                if (list.some((m) => m.id === prev)) sel.value = prev;
            });
        } catch (err) {
            console.warn('Dynamic model catalog unavailable, keeping fallback options:', err);
        }
    }
    loadDynamicModelCatalog();

    // Settings
    state.temperatureSource = 'preset';
    elements.temperatureSlider.addEventListener('input', (e) => {
        elements.tempValue.textContent = e.target.value;
        state.temperatureSource = 'explicit';
    });

    let confirmedModel = elements.modelSelect?.value || elements.quickModelSelect?.value || 'chat';
    let isSwitchingModel = false;

    const msOverlay = document.getElementById('modelSwitchOverlay');
    const msTitle = document.getElementById('modelSwitchTitle');
    const msPrev = document.getElementById('msPrevModel');
    const msTarget = document.getElementById('msTargetModel');
    const msProvider = document.getElementById('msProvider');
    const msMessage = document.getElementById('modelSwitchMessage');
    const msCloseBtn = document.getElementById('closeModelSwitchBtn');
    msCloseBtn?.addEventListener('click', () => msOverlay?.classList.add('hidden'));

    function setModelSwitchOverlay(visible, title, prev, target, provider, msg, showClose = false) {
        if (!msOverlay) return;
        if (!visible) {
            msOverlay.classList.add('hidden');
            return;
        }
        if (msTitle) msTitle.textContent = title;
        if (msPrev) msPrev.textContent = prev || '—';
        if (msTarget) msTarget.textContent = target || '—';
        if (msProvider) msProvider.textContent = provider || '—';
        if (msMessage) msMessage.textContent = msg;
        if (msCloseBtn) msCloseBtn.classList.toggle('hidden', !showClose);
        msOverlay.classList.remove('hidden');
    }

    function restoreModelSelectors(val) {
        if (elements.modelSelect) elements.modelSelect.value = val;
        if (elements.quickModelSelect) elements.quickModelSelect.value = val;
    }

    async function updateModelSelection(val) {
        if (!val || isSwitchingModel) {
            restoreModelSelectors(confirmedModel);
            return;
        }
        if (val === confirmedModel) return;

        const prevModel = confirmedModel;
        isSwitchingModel = true;
        if (elements.sendBtn) elements.sendBtn.disabled = true;

        setModelSwitchOverlay(
            true,
            'SOLICITANDO CAMBIO',
            prevModel,
            val,
            '—',
            'AS-Core está preparando el nuevo modelo.',
            false
        );

        try {
            if (msTitle) msTitle.textContent = 'CARGANDO NUEVO MODELO';
            const res = await fetch('/v1/models/select', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ model: val })
            });
            if (!res.ok) {
                const errText = await res.text().catch(() => '');
                throw new Error(`HTTP ${res.status}: ${errText || 'Error al seleccionar modelo'}`);
            }

            if (msTitle) msTitle.textContent = 'VERIFICANDO PROVIDER';
            const statusRes = await fetch('/v1/status');
            if (!statusRes.ok) {
                throw new Error(`No se pudo confirmar estado (HTTP ${statusRes.status})`);
            }
            const statusData = await statusRes.json();
            const activeModel = statusData.active_physical_model || statusData.selected_model || val;
            const activeProvider = statusData.active_provider || '—';

            confirmedModel = val;
            restoreModelSelectors(confirmedModel);
            if (elements.telModel) elements.telModel.textContent = activeModel;
            if (elements.telProvider) elements.telProvider.textContent = activeProvider;

            setModelSwitchOverlay(
                true,
                'MODELO LISTO',
                prevModel,
                confirmedModel,
                activeProvider,
                `Modelo activo confirmado en ${activeProvider}.`,
                false
            );
            setTimeout(() => msOverlay?.classList.add('hidden'), 650);
        } catch (e) {
            console.error('[UI-MODEL-SWITCH] Failed to select model:', e);
            restoreModelSelectors(prevModel);
            setModelSwitchOverlay(
                true,
                'ERROR EN EL CAMBIO',
                prevModel,
                val,
                '—',
                `No se pudo cambiar a '${val}'. Se mantiene '${prevModel}'. Detalle: ${e.message}`,
                true
            );
        } finally {
            isSwitchingModel = false;
            if (elements.sendBtn) elements.sendBtn.disabled = false;
        }
    }

    const presetProfileMap = {
        CODE: { temp: 0.1, tokens: 1024 },
        BALANCED: { temp: 0.5, tokens: 1024 },
        CREATIVE: { temp: 0.8, tokens: 1024 },
        AUTO: { temp: 0.5, tokens: 1024 }
    };

    function syncPresetFromProfile(profileVal) {
        if (!elements.presetSelect || elements.presetSelect.value === 'FROM_PROFILE') {
            const config = presetProfileMap[profileVal] || presetProfileMap.BALANCED;
            if (elements.temperatureSlider) {
                elements.temperatureSlider.value = config.temp;
                elements.tempValue.textContent = config.temp;
                state.temperatureSource = 'preset';
            }
            if (elements.maxTokensInput) {
                elements.maxTokensInput.value = config.tokens;
                state.maxTokensSource = 'preset';
            }
        }
    }

    if (elements.maxTokensInput) {
        elements.maxTokensInput.addEventListener('input', () => {
            state.maxTokensSource = 'explicit';
        });
    }

    function updateProfileSelection(val) {
        if (!val) return;
        if (elements.profileSelect) elements.profileSelect.value = val;
        if (elements.quickProfileSelect) elements.quickProfileSelect.value = val;
        if (elements.telMode) {
            elements.telMode.textContent = val;
            elements.telMode.className = 'telemetry-value text-accent-400 font-bold';
        }
        syncPresetFromProfile(val);
    }
    elements.quickModelSelect?.addEventListener('change', (e) => updateModelSelection(e.target.value));
    elements.modelSelect?.addEventListener('change', (e) => updateModelSelection(e.target.value));
    elements.quickProfileSelect?.addEventListener('change', (e) => updateProfileSelection(e.target.value));
    elements.profileSelect?.addEventListener('change', (e) => updateProfileSelection(e.target.value));

    elements.presetSelect?.addEventListener('change', (e) => {
        if (e.target.value === 'FROM_PROFILE') {
            const currentProfile = elements.profileSelect?.value || elements.quickProfileSelect?.value || 'AUTO';
            syncPresetFromProfile(currentProfile);
            return;
        }
        const presetMap = {
            PRECISE: { temp: 0.1, tokens: 4096 },
            BALANCED: { temp: 0.5, tokens: 4096 },
            CREATIVE: { temp: 0.8, tokens: 5120 }
        };
        const config = presetMap[e.target.value];
        if (config) {
            if (elements.temperatureSlider) {
                elements.temperatureSlider.value = config.temp;
                elements.tempValue.textContent = config.temp;
                state.temperatureSource = 'preset';
            }
            if (elements.maxTokensInput) {
                elements.maxTokensInput.value = config.tokens;
                state.maxTokensSource = 'preset';
            }
        }
    });

    // Global Hotkeys
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && state.isGenerating) {
            stopGeneration();
        }
        if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'k') {
            clearChat();
        }
    });

    // ── Core Logic ────────────────────────────────────────────

    async function handleSend() {
        if (state.isGenerating) return;

        const text = elements.messageInput.value.trim();
        if (!text) return;

        // UI Updates
        elements.messageInput.value = '';
        elements.messageInput.style.height = 'auto';
        elements.welcomeScreen.classList.add('hidden');
        elements.messagesContainer.classList.remove('hidden');
        elements.routingIndicator.classList.add('hidden');

        // Add user message
        appendMessage('user', text);
        state.chatHistory.push({ role: 'user', content: text });

        // Run skill suggestion engine on each user message
        if (window.skillsUI) {
            const docChips = document.getElementById('docChips');
            const docNames = docChips
                ? [...docChips.querySelectorAll('span[title]')]
                    .map(el => el.getAttribute('title') || '')
                : [];
            window.skillsUI.analyzeContext(text, docNames);
        }

        await startGeneration();
    }

    async function startGeneration() {
        state.isGenerating = true;
        const generationToken = Symbol('gen_' + Date.now());
        state.currentGenerationToken = generationToken;

        function isCurrentGeneration() {
            return state.currentGenerationToken === generationToken;
        }

        elements.sendBtn.classList.add('hidden');
        elements.stopBtn.classList.remove('hidden');
        elements.statusIndicator.className = 'status-dot status-busy';
        elements.telTps.textContent = '—';

        state.abortController = new AbortController();

        // Create assistant message bubble
        const msgId = 'msg-' + Date.now();
        const contentNode = appendMessage('assistant', '', msgId);
        contentNode.innerHTML = '<span class="typing-cursor"></span>';

        let fullText = '';
        const startTime = performance.now();
        let firstTokenTime = null;
        let tokenCount = 0;
        let wasUserAborted = false;  // true ONLY when user clicked Stop or pressed Escape
        let providerUsed = elements.telProvider?.textContent || '—';
        let modelUsed = null;

        const currentProfile = elements.profileSelect?.value || elements.quickProfileSelect?.value || 'AUTO';
        const currentModel = elements.modelSelect?.value || elements.quickModelSelect?.value || 'chat';

        const requestBody = {
            model: currentModel,
            profile: currentProfile,
            reasoning_effort: elements.effortSelect?.value || 'NORMAL',
            messages: state.chatHistory,
            temperature: parseFloat(elements.temperatureSlider.value),
            temperature_source: state.temperatureSource || 'preset',
            max_tokens: parseInt(elements.maxTokensInput.value, 10),
            max_tokens_source: state.maxTokensSource || 'preset',
            stream: true
        };

        const headers = {
            'Content-Type': 'application/json'
        };
        if (elements.presetSelect?.value && elements.presetSelect.value !== 'FROM_PROFILE') {
            headers['X-Runtime-Preset'] = elements.presetSelect.value;
        }
        // Read active skill from SkillsUI (authoritative state);
        // falls back to hidden #skillSelect for compatibility.
        const activeSkillId = window.skillsUI?.getActiveSkillId()
            || (() => {
                const sel = document.getElementById('skillSelect');
                return (sel && sel.value && sel.value !== 'none') ? sel.value : null;
            })();
        if (activeSkillId) {
            headers['X-Skill'] = activeSkillId;
        }
        if (window.memoryUI) {
            headers['X-Session-Id'] = window.memoryUI.getSessionId();
        }

        function finalizeGeneration(reason, userAborted) {
            if (!state.isGenerating && state.currentGenerationToken !== generationToken) return;

            state.isGenerating = false;
            state.currentGenerationToken = null;
            state.abortController = null;

            // Remove typing cursor from the entire DOM deterministically
            document.querySelectorAll('.typing-cursor').forEach(cursor => cursor.remove());

            const trimmedText = (fullText || '').trim();
            if (trimmedText) {
                const wasOpen = Boolean(contentNode.querySelector('.reasoning-block')?.open);
                contentNode.innerHTML = renderAssistantMessage(trimmedText, { isOpen: wasOpen, cursor: false });
            } else if (!contentNode.innerHTML.trim() || contentNode.innerHTML === '<span class="typing-cursor"></span>') {
                contentNode.innerHTML = '<span class="text-surface-400/60 text-sm italic">—</span>';
            }

            // Final TPS and TTFT
            const elapsedSec = (performance.now() - startTime) / 1000;
            const finalTps = elapsedSec > 0 ? (tokenCount / elapsedSec).toFixed(1) : '—';
            const ttftText = firstTokenTime ? `${(firstTokenTime - startTime).toFixed(0)} ms` : '—';
            const currentProfile = elements.profileSelect?.value || elements.quickProfileSelect?.value || 'AUTO';
            const currentModel = elements.modelSelect?.value || elements.quickModelSelect?.value || 'chat';
            const modeText = currentProfile;
            const totalDurationSec = elapsedSec.toFixed(2);

            if (elements.telTps) elements.telTps.textContent = finalTps;
            if (elements.telTokens) elements.telTokens.textContent = tokenCount;

            // Append live metadata footer badge
            if (trimmedText && !userAborted) {
                const metaBadge = document.createElement('div');
                metaBadge.className = 'mt-3 pt-2 border-t border-surface-800/60 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px] text-surface-400/75 select-none font-mono';
                metaBadge.innerHTML = `
                    <span class="text-accent-400 font-semibold">${modelUsed || currentModel}</span>
                    <span>•</span>
                    <span>${providerUsed} (${modeText})</span>
                    <span>•</span>
                    <span>${tokenCount} tok</span>
                    <span>•</span>
                    <span>TTFT: ${ttftText}</span>
                    <span>•</span>
                    <span class="text-emerald-400 font-medium">${finalTps} tok/s</span>
                    <span>•</span>
                    <span>${totalDurationSec}s</span>
                `;
                contentNode.appendChild(metaBadge);
            }

            if (trimmedText) {
                state.chatHistory.push({ role: 'assistant', content: trimmedText });
            }

            // Always restore controls deterministically
            elements.sendBtn.classList.remove('hidden');
            elements.stopBtn.classList.add('hidden');
            elements.statusIndicator.className = 'status-dot status-ready';

            if (userAborted && state.currentRequestId) {
                const modelId = elements.modelSelect.value;
                fetch(`/v1/cancel?request_id=${state.currentRequestId}&model_id=${modelId}`, { method: 'POST' }).catch(() => { });
            }
            state.currentRequestId = null;

            console.log(`[UI-LIFECYCLE] Generation finalized: ${reason}`);
        }

        // Safe watchdog timeout (3 minutes)
        const GENERATION_TIMEOUT_MS = 180000;
        const generationTimeout = setTimeout(() => {
            if (state.isGenerating && isCurrentGeneration()) {
                console.warn('[app.js] GENERATION_TIMEOUT (3m) — forcing cancellation and UI cleanup');
                if (state.abortController) {
                    state.abortController.abort();
                }
                if (state.currentRequestId) {
                    const modelId = elements.modelSelect.value;
                    fetch(`/v1/cancel?request_id=${state.currentRequestId}&model_id=${modelId}`, { method: 'POST' }).catch(() => { });
                }
                finalizeGeneration('GENERATION_TIMEOUT', false);
            }
        }, GENERATION_TIMEOUT_MS);

        try {
            const response = await fetch('/v1/chat/completions', {
                method: 'POST',
                headers: headers,
                body: JSON.stringify(requestBody),
                signal: state.abortController.signal
            });

            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }

            state.currentRequestId = response.headers.get('X-Request-ID');

            // Handle SSE Stream
            const reader = response.body.getReader();
            const decoder = new TextDecoder('utf-8');
            let buffer = '';

            while (true) {
                if (!isCurrentGeneration()) break;
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop(); // Keep incomplete line in buffer

                for (const line of lines) {
                    if (!isCurrentGeneration()) break;
                    if (line.startsWith('data: ')) {
                        const dataStr = line.substring(6).trim();
                        if (dataStr === '[DONE]') continue;

                        try {
                            const data = JSON.parse(dataStr);
                            const delta = data.choices[0]?.delta?.content || '';

                            if (fullText === '') {
                                contentNode.innerHTML = ''; // Remove typing cursor on first token
                            }

                            if (firstTokenTime === null && delta) {
                                firstTokenTime = performance.now();
                                const ttftMs = (firstTokenTime - startTime).toFixed(0);
                                if (elements.telTtft) elements.telTtft.textContent = `${ttftMs} ms`;
                            }

                            if (data.provider) providerUsed = data.provider;

                            if (data.model && !modelUsed) {
                                modelUsed = data.model;
                                updateRoutingIndicator(modelUsed);
                                elements.telModel.textContent = modelUsed;
                                elements.telProvider.textContent = data.provider || elements.telProvider?.textContent || '—';
                            }

                            fullText += delta;

                            // Basic token counting heuristic
                            tokenCount += delta.split(/\s+/).filter(x => x).length;
                            if (elements.telTokens) elements.telTokens.textContent = tokenCount;

                            // Calculate TPS every ~10 tokens to avoid UI thrashing
                            if (tokenCount % 10 === 0) {
                                const elapsedSec = (performance.now() - startTime) / 1000;
                                if (elapsedSec > 0) {
                                    elements.telTps.textContent = (tokenCount / elapsedSec).toFixed(1);
                                }
                            }

                            contentNode.innerHTML = renderAssistantMessage(fullText, {
                                isOpen: Boolean(contentNode.querySelector('.reasoning-block')?.open),
                                cursor: true,
                            });
                            elements.messagesContainer.scrollTop = elements.messagesContainer.scrollHeight;

                        } catch (e) {
                            console.warn('Error parsing SSE chunk:', e, dataStr);
                        }
                    }
                }
            }
        } catch (e) {
            if (e.name === 'AbortError') {
                wasUserAborted = true;
                console.log('Generation stopped by user or timeout');
            } else {
                console.error('Generation error:', e);
                fullText += `\n\n**[Error: ${e.message}]**`;
            }
        } finally {
            clearTimeout(generationTimeout);
            if (isCurrentGeneration()) {
                finalizeGeneration(wasUserAborted ? 'USER_ABORTED' : 'COMPLETED', wasUserAborted);
            }

            // Check if we need to refresh the title of the active chat
            const activeSessionId = localStorage.getItem('as_active_session_id');
            const activeProjId = localStorage.getItem('as_active_project_id');
            const activeProj = projectsList.find(p => p.id === activeProjId);
            const currentChat = activeProj?.chats.find(c => c.session_id === activeSessionId);
            if (currentChat && (currentChat.title === 'Nuevo Chat' || currentChat.title.startsWith('Chat '))) {
                setTimeout(async () => {
                    try {
                        const res = await fetch(`/v1/projects/${activeProjId}/chats/${activeSessionId}`);
                        if (res.ok) {
                            const updatedChat = await res.json();
                            if (updatedChat.title !== currentChat.title) {
                                currentChat.title = updatedChat.title;
                                renderSidebar();
                            }
                        }
                    } catch (err) {
                        console.error('Error updating chat title:', err);
                    }
                }, 500);
            }
        }
    }


    async function stopGeneration() {
        if (!state.isGenerating) return;

        if (state.abortController) {
            state.abortController.abort(); // Cancels fetch
        }

        elements.sendBtn.classList.remove('hidden');
        elements.stopBtn.classList.add('hidden');
        elements.statusIndicator.className = 'status-dot status-ready';
        document.querySelectorAll('.typing-cursor').forEach(cursor => cursor.remove());
    }

    function clearChat() {
        const newChatBtn = document.getElementById('newChatBtn');
        if (newChatBtn) {
            newChatBtn.click();
            return;
        }

        if (state.isGenerating) stopGeneration();

        state.chatHistory = [];
        elements.messagesContainer.innerHTML = '';
        elements.messagesContainer.classList.add('hidden');
        elements.welcomeScreen.classList.remove('hidden');
        elements.routingIndicator.classList.add('hidden');
        elements.telModel.textContent = '—';
        elements.telTps.textContent = '—';

        // Reset skills UI state
        if (window.skillsUI) {
            window.skillsUI.deactivateSkill();
            window.skillsUI.dismissedSuggs?.clear();
            window.skillsUI._hideSuggestionBar();
        }

        // Generate new session ID to start completely clean
        const newSessionId = 'session_' + Date.now() + '_' + Math.random().toString(36).substring(2, 11);
        if (window.memoryUI) {
            window.memoryUI.setSessionId(newSessionId);
            window.memoryUI.refresh();
        }

        // Refresh document list to reflect new session ID scope (chips should disappear)
        if (window.refreshDocumentList) {
            window.refreshDocumentList();
        }

        elements.messageInput.focus();
    }

    // Expose clearChat globally so document_ui.js can invoke it
    window.clearChat = clearChat;

    function appendMessage(role, text, msgId = null) {
        const div = document.createElement('div');
        div.className = `message message-${role}`;

        const inner = document.createElement('div');
        inner.className = 'message-inner';

        const avatar = document.createElement('div');
        avatar.className = `message-avatar avatar-${role}`;
        avatar.textContent = role === 'user' ? 'U' : 'AI';

        const content = document.createElement('div');
        content.className = 'message-content';
        if (msgId) content.id = msgId;

        if (text) {
            content.innerHTML = role === 'assistant'
                ? renderAssistantMessage(text, { isOpen: false, cursor: false })
                : formatMarkdown(text);
        }

        inner.appendChild(avatar);
        inner.appendChild(content);
        div.appendChild(inner);

        elements.messagesContainer.appendChild(div);
        elements.messagesContainer.scrollTop = elements.messagesContainer.scrollHeight;

        return content;
    }

    function updateRoutingIndicator(modelId) {
        elements.routingIndicator.classList.remove('hidden');
        elements.routingIndicator.textContent = modelId;

        if (modelId === 'chat') {
            elements.routingIndicator.className = 'routing-indicator routing-reasoning';
        } else if (modelId === 'code') {
            elements.routingIndicator.className = 'routing-indicator routing-coding';
        } else {
            elements.routingIndicator.className = 'routing-indicator';
            elements.routingIndicator.style.background = 'rgba(225, 229, 235, 0.1)';
        }
    }

    // ── Offline Safe LaTeX + Markdown + Collapsible Explanation ──
    function escapeHtml(str) {
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;');
    }

    function readBracedArg(src, startIdx) {
        if (src[startIdx] !== '{') return null;
        let depth = 0;
        for (let i = startIdx; i < src.length; i++) {
            if (src[i] === '{') depth++;
            else if (src[i] === '}') {
                depth--;
                if (depth === 0) {
                    return { content: src.slice(startIdx + 1, i), end: i + 1 };
                }
            }
        }
        return null;
    }

    function renderLatexInner(raw) {
        let s = escapeHtml(raw.trim());

        // Balanced commands: \frac{a}{b}, \text{...}, \mathrm{...}, \mathbf{...}, \sqrt{...}
        let guard = 0;
        while (guard++ < 40) {
            let changed = false;

            const fracIdx = s.indexOf('\\frac{');
            if (fracIdx !== -1) {
                const num = readBracedArg(s, fracIdx + 5);
                if (num && s[num.end] === '{') {
                    const den = readBracedArg(s, num.end);
                    if (den) {
                        const repl = `<span class="math-frac"><span class="math-num">${renderLatexInner(num.content)}</span><span class="math-den">${renderLatexInner(den.content)}</span></span>`;
                        s = s.slice(0, fracIdx) + repl + s.slice(den.end);
                        changed = true;
                        continue;
                    }
                }
            }

            const textMatch = s.match(/\\(text|mathrm|mathbf)\{/);
            if (textMatch) {
                const idx = textMatch.index;
                const cmd = textMatch[1];
                const arg = readBracedArg(s, idx + textMatch[0].length - 1);
                if (arg) {
                    const inner = cmd === 'mathbf'
                        ? `<strong class="math-text">${arg.content}</strong>`
                        : `<span class="math-text">${arg.content}</span>`;
                    s = s.slice(0, idx) + inner + s.slice(arg.end);
                    changed = true;
                    continue;
                }
            }

            const sqrtIdx = s.indexOf('\\sqrt{');
            if (sqrtIdx !== -1) {
                const arg = readBracedArg(s, sqrtIdx + 5);
                if (arg) {
                    const repl = `√(<span class="math-sqrt">${renderLatexInner(arg.content)}</span>)`;
                    s = s.slice(0, sqrtIdx) + repl + s.slice(arg.end);
                    changed = true;
                    continue;
                }
            }

            if (!changed) break;
        }

        // Common LaTeX symbols & Greek letters
        const symbols = [
            [/\\rightarrow|\\to(?![a-zA-Z])/g, '→'],
            [/\\leftarrow/g, '←'],
            [/\\leftrightarrow/g, '↔'],
            [/\\Rightarrow/g, '⇒'],
            [/\\neg|\\lnot/g, '¬'],
            [/\\times/g, '×'],
            [/\\cdot/g, '·'],
            [/\\div/g, '÷'],
            [/\\leq|\\le(?![a-zA-Z])/g, '≤'],
            [/\\geq|\\ge(?![a-zA-Z])/g, '≥'],
            [/\\neq|\\ne(?![a-zA-Z])/g, '≠'],
            [/\\approx/g, '≈'],
            [/\\pm/g, '±'],
            [/\\sum/g, '∑'],
            [/\\prod/g, '∏'],
            [/\\infty/g, '∞'],
            [/\\notin/g, '∉'],
            [/\\in(?![a-zA-Z])/g, '∈'],
            [/\\subset/g, '⊂'],
            [/\\cup/g, '∪'],
            [/\\cap/g, '∩'],
            [/\\alpha/g, 'α'],
            [/\\beta/g, 'β'],
            [/\\gamma/g, 'γ'],
            [/\\delta/g, 'δ'],
            [/\\Delta/g, 'Δ'],
            [/\\theta/g, 'θ'],
            [/\\lambda/g, 'λ'],
            [/\\mu/g, 'μ'],
            [/\\pi/g, 'π'],
            [/\\sigma/g, 'σ'],
            [/\\Sigma/g, 'Σ'],
            [/\\omega/g, 'ω'],
            [/\\%/g, '%'],
            [/\\\$/g, '$'],
            [/\\(?:,|;|quad|qquad| )/g, ' '],
            [/\\left|\\right/g, ''],
        ];
        for (const [re, rep] of symbols) {
            s = s.replace(re, rep);
        }

        // Subscripts & superscripts (braced then single char)
        s = s.replace(/\^\{([^{}]+)\}/g, '<sup>$1</sup>');
        s = s.replace(/_\{([^{}]+)\}/g, '<sub>$1</sub>');
        s = s.replace(/\^([a-zA-Z0-9+\-]+)/g, '<sup>$1</sup>');
        s = s.replace(/_([a-zA-Z0-9]+)/g, '<sub>$1</sub>');

        return s;
    }

    function renderLatex(expr, displayMode = false) {
        const rendered = renderLatexInner(expr);
        return displayMode
            ? `<div class="math-block">${rendered}</div>`
            : `<span class="math-inline">${rendered}</span>`;
    }

    function formatMarkdown(text) {
        if (!text) return '';

        const placeholders = [];
        const stash = (html) => {
            const key = `\u0000PH${placeholders.length}\u0000`;
            placeholders.push(html);
            return key;
        };

        let src = String(text);

        // 1. Protect fenced code blocks first
        src = src.replace(/```([a-z0-9_-]*)\n([\s\S]*?)```/gi, (_, lang, code) => {
            return stash(`<pre><code class="language-${escapeHtml(lang)}">${escapeHtml(code)}</code></pre>`);
        });

        // 2. Protect inline code
        src = src.replace(/`([^`\n]+)`/g, (_, code) => {
            return stash(`<code>${escapeHtml(code)}</code>`);
        });

        // 3. Protect block math: $$...$$ and \[...\]
        src = src.replace(/\$\$([\s\S]+?)\$\$/g, (_, expr) => stash(renderLatex(expr, true)));
        src = src.replace(/\\\[([\s\S]+?)\\\]/g, (_, expr) => stash(renderLatex(expr, true)));

        // 4. Protect inline math: \(...\) and $...$ (skip literal prices like $100 / $10M)
        src = src.replace(/\\\(([\s\S]+?)\\\)/g, (_, expr) => stash(renderLatex(expr, false)));
        src = src.replace(/\$([^\s$][^$\n]*?[^\s$]|[^\s$])\$/g, (match, expr) => {
            // Skip plain currency-like snippets (e.g. "$100 y $200")
            if (/^\d[\d.,]*[kKmMbB]?$/.test(expr.trim())) return match;
            return stash(renderLatex(expr, false));
        });

        // 5. Escape remaining HTML safely
        let html = escapeHtml(src);

        // 6. Headings (### / ## / #)
        html = html.replace(/^(#{1,3})\s+(.+)$/gm, (_, hashes, title) => {
            return `<div class="md-heading md-h${hashes.length}">${title}</div>`;
        });

        // 7. Bold & italic
        html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
        html = html.replace(/(^|[^\*])\*([^\s*][^*]*?)\*(?!\*)/g, '$1<em>$2</em>');

        // 8. Bullet / numbered list lines
        html = html.replace(/^(?:[-*•]|\d+\.)\s+(.+)$/gm, '<div class="md-list-item">• $1</div>');

        // 9. Capability visual execution tag
        html = html.replace(
            /⚙️\s*(?:&lt;strong&gt;|<strong>)\[Running\s+([a-zA-Z0-9_\-\.]+)\.\.\.\](?:&lt;\/strong&gt;|<\/strong>)/g,
            '<div class="agent-tool-execution"><span class="tool-icon">⚙️</span> <span class="tool-name">Running $1</span></div>'
        );

        // 10. Line breaks (collapse extra breaks immediately after block elements)
        html = html.replace(/\n/g, '<br>');
        html = html.replace(/(<\/div>)<br>/g, '$1');

        // 11. Restore placeholders (math & code)
        html = html.replace(/\u0000PH(\d+)\u0000/g, (_, idx) => placeholders[Number(idx)] ?? '');

        return html;
    }

    // Presentation-only split: separates explicit user-facing explanatory section
    // into a collapsible "Razonamiento" block without altering stored content
    // and without touching any private/native thought channel.
    function splitUserExplanation(text) {
        if (!text) return { main: '', explanation: '' };
        const src = String(text);

        // Priority 1: Final-answer header after explanatory development
        // Recognizes plain, bold, or heading forms of:
        //   Respuesta:, Respuesta final:, Resultado:, Conclusión:
        const answerRe = /(?:^|\n)[ \t]*(?:#{1,3}[ \t]+|\*\*)?(Respuesta(?:[ \t]+final)?|Resultado|Conclusi[oó]n)(?::?\*\*|\*\*:?|:)[ \t]*/gi;
        let lastAnswerMatch = null;
        let m;
        while ((m = answerRe.exec(src)) !== null) {
            lastAnswerMatch = m;
        }
        if (lastAnswerMatch) {
            const rawBefore = src.slice(0, lastAnswerMatch.index).trim();
            let after = src.slice(lastAnswerMatch.index + lastAnswerMatch[0].length).trim();

            if (rawBefore && after) {
                // Keep any trailing Verificación / Comprobación section inside Razonamiento
                const verifRe = /\n{1,2}[ \t]*(?:#{1,3}[ \t]+|\*\*)?(Verificaci[oó]n|Comprobaci[oó]n)(?::?\*\*|\*\*:?|:)/i;
                const vMatch = after.match(verifRe);
                let trailingVerif = '';
                if (vMatch && vMatch.index !== undefined) {
                    trailingVerif = after.slice(vMatch.index).trim();
                    after = after.slice(0, vMatch.index).trim();
                }

                // Strip generic filler intro lines from main if any accidentally precede the answer
                const fillerLineRe = /^(?:aqu[ií]\s+(?:est[aá]|tienes)\s+la\s+soluci[oó]n(?:\s+al\s+problema)?|a\s+continuaci[oó]n\s+se\s+(?:muestra|presenta)\s+la\s+soluci[oó]n)[:.\s]*$/i;
                const answerLines = after.split('\n');
                while (answerLines.length > 1 && fillerLineRe.test(answerLines[0].trim())) {
                    answerLines.shift();
                }
                const main = answerLines.join('\n').trim();

                if (main) {
                    const explanationParts = [rawBefore];
                    if (trailingVerif) explanationParts.push(trailingVerif);
                    return { main, explanation: explanationParts.join('\n\n') };
                }
            }
        }

        // Priority 2: Explicit explanation section after main answer
        const markerRe = /\n{1,2}(?:(?:#{1,3}\s+)|\*\*)(Raz[oó]n|Razonamiento|An[aá]lisis|Explicaci[oó]n|Desarrollo|C[aá]lculo|Paso a paso|Justificaci[oó]n|Demostraci[oó]n)(?::?\*\*|\*\*:?|:?)\s*\n?/i;
        const match = src.match(markerRe);
        if (!match || match.index === undefined) {
            return { main: src, explanation: '' };
        }
        const main = src.slice(0, match.index).trim();
        const explanation = src.slice(match.index).trim();
        if (!main || !explanation) {
            return { main: src, explanation: '' };
        }
        return { main, explanation };
    }

    function renderAssistantMessage(text, opts = {}) {
        const { isOpen = false, cursor = false } = opts;
        const cursorHtml = cursor ? '<span class="typing-cursor"></span>' : '';
        if (!text) return cursorHtml;

        const { main, explanation } = splitUserExplanation(text);
        if (!explanation) {
            return formatMarkdown(main) + cursorHtml;
        }
        const openAttr = isOpen ? ' open' : '';
        return (
            `<div class="response-main">${formatMarkdown(main)}</div>` +
            `<details class="reasoning-block"${openAttr}>` +
                `<summary class="reasoning-summary">Razonamiento</summary>` +
                `<div class="reasoning-body">${formatMarkdown(explanation)}</div>` +
            `</details>` +
            cursorHtml
        );
    }

    // ── Telemetry Polling ─────────────────────────────────────
    async function pollStatus() {
        try {
            const res = await fetch('/v1/status');
            if (res.ok) {
                const data = await res.json();
                if (data.ram_available_mb) {
                    elements.telRam.textContent = `${Math.round(data.ram_available_mb / 1024 * 10) / 10} GB free`;
                }
                if (data.gpu && data.gpu.vram_free_mb !== undefined) {
                    elements.telVram.textContent = `${Math.round(data.gpu.vram_free_mb / 1024 * 10) / 10} GB free`;
                }
                if (data.active_provider && elements.telProvider) {
                    elements.telProvider.textContent = data.active_provider;
                }
                if (data.provider && data.provider.status) {
                    if (state.isGenerating) {
                        elements.statusIndicator.className = 'status-dot status-busy';
                    } else if (data.provider.status === 'ready') {
                        elements.statusIndicator.className = 'status-dot status-ready';
                    } else {
                        elements.statusIndicator.className = 'status-dot status-error';
                    }
                }
            }
        } catch (e) {
            // Silently fail telemetry on connection error only if not generating
            if (!state.isGenerating) {
                elements.statusIndicator.className = 'status-dot status-error';
            }
        }
    }

    // Start polling
    setInterval(pollStatus, 5000);
    pollStatus();

    // Initialize Capabilities UI if loaded
    if (window.capabilitiesUI) {
        window.capabilitiesUI.init();
    }

    // NOTE: SkillsUI self-initializes via its own DOMContentLoaded in skills_ui.js.
    // No explicit .init() call needed here.
    if (!window.skillsUI) {
        console.warn('[app.js] window.skillsUI not found — ensure /static/skills_ui.js loads before app.js');
    }

    // ── Projects and Chats Management (Fase 5.1 Refinement) ───────
    const newProjBtn = document.getElementById('newProjectBtn');
    const newChatBtn = document.getElementById('newChatBtn');

    let projectsList = []; // stores all projects with their chats
    let expandedProjects = new Set(); // stores IDs of expanded projects (in memory)

    async function loadChatHistory(projectId, sessionId) {
        try {
            const res = await fetch(`/v1/projects/${projectId}/chats/${sessionId}/messages`);
            if (res.ok) {
                const messages = await res.json();
                state.chatHistory = [];
                elements.messagesContainer.innerHTML = '';
                if (messages && messages.length > 0) {
                    elements.welcomeScreen.classList.add('hidden');
                    elements.messagesContainer.classList.remove('hidden');
                    messages.forEach(msg => {
                        appendMessage(msg.role, msg.content);
                        state.chatHistory.push({ role: msg.role, content: msg.content });
                    });
                    elements.messagesContainer.scrollTop = elements.messagesContainer.scrollHeight;
                } else {
                    elements.welcomeScreen.classList.remove('hidden');
                    elements.messagesContainer.classList.add('hidden');
                }
            }
        } catch (err) {
            console.error('Error loading chat history:', err);
        }
    }

    async function initProjectsSystem() {
        const sidebarContent = document.getElementById('sidebarContent');
        if (!sidebarContent) return;

        // Load projects from API
        let projects = [];
        try {
            const res = await fetch('/v1/projects');
            if (res.ok) {
                projects = await res.json();
            }
        } catch (err) {
            console.error('Error loading projects:', err);
        }

        // Fetch chats for each project in parallel
        projectsList = await Promise.all(projects.map(async (p) => {
            let chats = [];
            try {
                const res = await fetch(`/v1/projects/${p.id}/chats`);
                if (res.ok) {
                    chats = await res.json();
                }
            } catch (err) {
                console.error(`Error loading chats for project ${p.id}:`, err);
            }
            return { ...p, chats };
        }));

        // Resolve active project
        let activeProjId = localStorage.getItem('as_active_project_id');
        const generalProj = projectsList.find(p => p.slug === 'general');
        if (!activeProjId || !projectsList.some(p => p.id === activeProjId)) {
            activeProjId = generalProj ? generalProj.id : (projectsList[0]?.id || '');
        }
        if (activeProjId) {
            localStorage.setItem('as_active_project_id', activeProjId);
            // By default, expand the active project
            expandedProjects.add(activeProjId);
        }

        // Resolve active chat (session_id)
        let activeSessionId = localStorage.getItem('as_active_session_id');
        const activeProj = projectsList.find(p => p.id === activeProjId);
        
        if (activeProj) {
            if (!activeSessionId || !activeProj.chats.some(c => c.session_id === activeSessionId)) {
                if (activeProj.chats.length > 0) {
                    activeSessionId = activeProj.chats[0].session_id;
                } else {
                    // Create a new chat on backend
                    const newSid = 'session_' + Date.now() + '_' + Math.random().toString(36).substring(2, 11);
                    const title = 'Chat ' + new Date().toLocaleTimeString();
                    try {
                        const res = await fetch(`/v1/projects/${activeProjId}/chats`, {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ session_id: newSid, title: title })
                        });
                        if (res.ok) {
                            const newChat = await res.json();
                            activeSessionId = newChat.session_id;
                            activeProj.chats.push(newChat);
                        } else {
                            activeSessionId = newSid;
                        }
                    } catch (err) {
                        console.error('Error creating chat:', err);
                        activeSessionId = newSid;
                    }
                }
            }
        }

        if (activeSessionId && activeProjId) {
            localStorage.setItem('as_active_session_id', activeSessionId);
            if (window.memoryUI) {
                window.memoryUI.setSessionId(activeSessionId);
            }
            if (window.refreshDocumentList) {
                window.refreshDocumentList();
            }
            await loadChatHistory(activeProjId, activeSessionId);
        }

        renderSidebar();
    }

    function renderSidebar() {
        const sidebarContent = document.getElementById('sidebarContent');
        if (!sidebarContent) return;

        const activeProjId = localStorage.getItem('as_active_project_id');
        const activeSessionId = localStorage.getItem('as_active_session_id');

        sidebarContent.innerHTML = '';

        if (projectsList.length === 0) {
            sidebarContent.innerHTML = '<div class="text-xs text-surface-400/60 text-center py-4">Sin proyectos.</div>';
            return;
        }

        projectsList.forEach(proj => {
            const isExpanded = expandedProjects.has(proj.id);
            const isActiveProj = proj.id === activeProjId;

            // Project container
            const container = document.createElement('div');
            container.className = `proj-container ${isExpanded ? 'expanded' : ''} ${isActiveProj ? 'active-proj' : ''}`;

            // Project header (accordion toggle)
            const header = document.createElement('div');
            header.className = 'proj-header';
            
            const titleWrapper = document.createElement('div');
            titleWrapper.className = 'proj-title-wrapper';
            
            const folderIcon = document.createElement('span');
            folderIcon.textContent = proj.slug === 'general' ? '🏠' : '📁';
            
            const titleSpan = document.createElement('span');
            titleSpan.className = 'truncate max-w-[120px]';
            titleSpan.textContent = proj.name;
            titleSpan.title = proj.name;

            titleWrapper.appendChild(folderIcon);
            titleWrapper.appendChild(titleSpan);

            const arrow = document.createElement('span');
            arrow.className = 'proj-arrow';
            arrow.textContent = '▶';

            const rightSide = document.createElement('div');
            rightSide.className = 'proj-right-side';

            // Project actions (only for non-default projects)
            if (proj.slug !== 'general') {
                const projActions = document.createElement('div');
                projActions.className = 'proj-actions';

                const projRenameBtn = document.createElement('button');
                projRenameBtn.className = 'chat-action-btn';
                projRenameBtn.innerHTML = '✏️';
                projRenameBtn.title = 'Renombrar proyecto';
                projRenameBtn.addEventListener('click', (e) => {
                    e.stopPropagation();
                    showInlineModal({
                        title: 'Renombrar Proyecto',
                        label: 'Nuevo nombre:',
                        placeholder: proj.name,
                        defaultValue: proj.name,
                        confirmText: 'Guardar',
                        onConfirm: async (newName) => {
                            try {
                                const res = await fetch(`/v1/projects/${proj.id}`, {
                                    method: 'PATCH',
                                    headers: { 'Content-Type': 'application/json' },
                                    body: JSON.stringify({ title: newName.trim() })
                                });
                                if (res.ok) {
                                    proj.name = newName.trim();
                                    renderSidebar();
                                }
                            } catch (err) {
                                console.error('Error renombrando proyecto:', err);
                            }
                        }
                    });
                });

                const projDeleteBtn = document.createElement('button');
                projDeleteBtn.className = 'chat-action-btn';
                projDeleteBtn.innerHTML = '🗑️';
                projDeleteBtn.title = 'Eliminar proyecto';
                projDeleteBtn.addEventListener('click', (e) => {
                    e.stopPropagation();
                    showInlineModal({
                        title: 'Eliminar Proyecto',
                        message: `¿Eliminar "${proj.name}" y todos sus chats? Esta acción no se puede deshacer.`,
                        confirmText: 'Eliminar',
                        confirmClass: 'modal-btn-danger',
                        onConfirm: async () => {
                            try {
                                const res = await fetch(`/v1/projects/${proj.id}`, { method: 'DELETE' });
                                if (res.ok) {
                                    // If active project was deleted, fall back to general
                                    if (proj.id === localStorage.getItem('as_active_project_id')) {
                                        const general = projectsList.find(p => p.slug === 'general');
                                        if (general) {
                                            localStorage.setItem('as_active_project_id', general.id);
                                            localStorage.removeItem('as_active_session_id');
                                        }
                                        clearChatUI();
                                    }
                                    projectsList = projectsList.filter(p => p.id !== proj.id);
                                    expandedProjects.delete(proj.id);
                                    await initProjectsSystem();
                                }
                            } catch (err) {
                                console.error('Error eliminando proyecto:', err);
                            }
                        }
                    });
                });

                projActions.appendChild(projRenameBtn);
                projActions.appendChild(projDeleteBtn);
                rightSide.appendChild(projActions);
            }

            rightSide.appendChild(arrow);
            header.appendChild(titleWrapper);
            header.appendChild(rightSide);

            // Toggle expansion on click header
            header.addEventListener('click', (e) => {
                if (isExpanded) {
                    expandedProjects.delete(proj.id);
                } else {
                    expandedProjects.add(proj.id);
                }
                renderSidebar();
            });


            // Chat list container
            const chatList = document.createElement('div');
            chatList.className = 'chat-list';

            if (proj.chats && proj.chats.length > 0) {
                proj.chats.forEach(chat => {
                    const isActiveChat = chat.session_id === activeSessionId;
                    
                    const chatItem = document.createElement('div');
                    chatItem.className = `chat-item ${isActiveChat ? 'active-chat' : ''}`;
                    
                    const chatTitle = document.createElement('span');
                    chatTitle.className = 'chat-title-text truncate max-w-[120px]';
                    chatTitle.textContent = chat.title || 'Chat sin título';
                    chatTitle.title = chat.title;

                    chatItem.appendChild(chatTitle);

                    // Actions Container
                    const actionsDiv = document.createElement('div');
                    actionsDiv.className = 'chat-actions';

                    const renameBtn = document.createElement('button');
                    renameBtn.className = 'chat-action-btn rename-chat-btn';
                    renameBtn.innerHTML = '✏️';
                    renameBtn.title = 'Renombrar';
                    renameBtn.addEventListener('click', (e) => {
                        e.stopPropagation();
                        e.preventDefault();
                        showInlineModal({
                            title: 'Renombrar Chat',
                            label: 'Nuevo nombre:',
                            placeholder: chat.title,
                            defaultValue: chat.title,
                            confirmText: 'Guardar',
                            onConfirm: async (newTitle) => {
                                try {
                                    const res = await fetch(`/v1/projects/${proj.id}/chats/${chat.session_id}`, {
                                        method: 'PATCH',
                                        headers: { 'Content-Type': 'application/json' },
                                        body: JSON.stringify({ title: newTitle.trim() })
                                    });
                                    if (res.ok) {
                                        chat.title = newTitle.trim();
                                        renderSidebar();
                                    }
                                } catch (err) {
                                    console.error('Error renombrando chat:', err);
                                }
                            }
                        });
                    });

                    const deleteBtn = document.createElement('button');
                    deleteBtn.className = 'chat-action-btn delete-chat-btn';
                    deleteBtn.innerHTML = '🗑️';
                    deleteBtn.title = 'Eliminar';
                    deleteBtn.addEventListener('click', (e) => {
                        e.stopPropagation();
                        e.preventDefault();
                        showInlineModal({
                            title: 'Eliminar Chat',
                            message: `¿Eliminar "${chat.title}"? Esta acción no se puede deshacer.`,
                            confirmText: 'Eliminar',
                            confirmClass: 'modal-btn-danger',
                            onConfirm: async () => {
                                try {
                                    const res = await fetch(`/v1/projects/${proj.id}/chats/${chat.session_id}`, {
                                        method: 'DELETE'
                                    });
                                    if (res.ok) {
                                        if (chat.session_id === activeSessionId) {
                                            localStorage.removeItem('as_active_session_id');
                                            clearChatUI();
                                        }
                                        proj.chats = proj.chats.filter(c => c.session_id !== chat.session_id);
                                        const newActiveSid = localStorage.getItem('as_active_session_id');
                                        if (!newActiveSid) {
                                            const ap = projectsList.find(p => p.id === localStorage.getItem('as_active_project_id'));
                                            if (ap && ap.chats.length > 0) {
                                                const sid = ap.chats[0].session_id;
                                                localStorage.setItem('as_active_session_id', sid);
                                                await loadChatHistory(ap.id, sid);
                                            }
                                        }
                                        renderSidebar();
                                    }
                                } catch (err) {
                                    console.error('Error eliminando chat:', err);
                                }
                            }
                        });
                    });

                    actionsDiv.appendChild(renameBtn);
                    actionsDiv.appendChild(deleteBtn);
                    chatItem.appendChild(actionsDiv);

                    // Switch chat on click
                    chatItem.addEventListener('click', (e) => {
                        e.stopPropagation();
                        if (chat.session_id === activeSessionId && isActiveProj) return;

                        localStorage.setItem('as_active_project_id', proj.id);
                        localStorage.setItem('as_active_session_id', chat.session_id);
                        
                        clearChatUI();
                        
                        if (window.memoryUI) {
                            window.memoryUI.setSessionId(chat.session_id);
                            window.memoryUI.refresh();
                        }
                        if (window.refreshDocumentList) {
                            window.refreshDocumentList();
                        }

                        loadChatHistory(proj.id, chat.session_id);
                        renderSidebar();
                    });

                    chatList.appendChild(chatItem);
                });
            } else {
                const emptyItem = document.createElement('div');
                emptyItem.className = 'text-[10px] text-surface-500 italic px-2 py-1';
                emptyItem.textContent = 'Sin chats';
                chatList.appendChild(emptyItem);
            }

            container.appendChild(header);
            container.appendChild(chatList);
            sidebarContent.appendChild(container);
        });
    }

    newProjBtn?.addEventListener('click', () => {
        showInlineModal({
            title: 'Nuevo Proyecto',
            label: 'Nombre:',
            placeholder: 'Ej: Marketing',
            confirmText: 'Crear',
            onConfirm: async (name) => {
                const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
                if (!slug) return;
                try {
                    const res = await fetch('/v1/projects', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name, slug })
                    });
                    if (res.ok) {
                        const newProj = await res.json();
                        localStorage.setItem('as_active_project_id', newProj.id);
                        localStorage.removeItem('as_active_session_id');
                        clearChatUI();
                        await initProjectsSystem();
                    } else {
                        const err = await res.json().catch(() => ({ detail: 'Error desconocido' }));
                        console.error('Error al crear proyecto:', err.detail);
                    }
                } catch (err) {
                    console.error('Error de conexión:', err.message);
                }
            }
        });
    });

    newChatBtn?.addEventListener('click', async () => {
        const projId = localStorage.getItem('as_active_project_id');
        if (!projId) {
            alert('Selecciona o crea un proyecto primero.');
            return;
        }

        const newSid = 'session_' + Date.now() + '_' + Math.random().toString(36).substring(2, 11);
        const title = 'Chat ' + new Date().toLocaleTimeString();

        try {
            const res = await fetch(`/v1/projects/${projId}/chats`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session_id: newSid, title: title })
            });
            if (res.ok) {
                const newChat = await res.json();
                localStorage.setItem('as_active_session_id', newChat.session_id);
                clearChatUI();
                await initProjectsSystem();
            } else {
                alert('Error al crear chat');
            }
        } catch (err) {
            alert('Error: ' + err.message);
        }
    });

    function clearChatUI() {
        if (state.isGenerating) stopGeneration();
        state.chatHistory = [];
        elements.messagesContainer.innerHTML = '';
        elements.messagesContainer.classList.add('hidden');
        elements.welcomeScreen.classList.remove('hidden');
        elements.routingIndicator.classList.add('hidden');
        elements.telModel.textContent = '—';
        elements.telTps.textContent = '—';
        if (window.skillsUI) {
            window.skillsUI.deactivateSkill();
            window.skillsUI.dismissedSuggs?.clear();
            window.skillsUI._hideSuggestionBar();
        }
        elements.messageInput.focus();
    }

    // ── Inline Modal (replaces native prompt/confirm) ────────────
    function showInlineModal({ title = '', label = '', placeholder = '', defaultValue = '', message = '', confirmText = 'Confirmar', confirmClass = 'modal-btn-primary', onConfirm }) {
        // Remove any existing modal
        document.getElementById('as-inline-modal')?.remove();

        const isConfirm = !label; // no label = confirm-only dialog

        const overlay = document.createElement('div');
        overlay.id = 'as-inline-modal';
        overlay.className = 'modal-overlay';

        const box = document.createElement('div');
        box.className = 'modal-box';

        const titleEl = document.createElement('div');
        titleEl.className = 'modal-title';
        titleEl.textContent = title;
        box.appendChild(titleEl);

        let input = null;
        if (label) {
            const labelEl = document.createElement('label');
            labelEl.className = 'modal-label';
            labelEl.textContent = label;
            box.appendChild(labelEl);

            input = document.createElement('input');
            input.type = 'text';
            input.className = 'modal-input';
            input.placeholder = placeholder;
            input.value = defaultValue;
            box.appendChild(input);
        } else if (message) {
            const msgEl = document.createElement('p');
            msgEl.className = 'modal-message';
            msgEl.textContent = message;
            box.appendChild(msgEl);
        }

        const actions = document.createElement('div');
        actions.className = 'modal-actions';

        const cancelBtn = document.createElement('button');
        cancelBtn.className = 'modal-btn modal-btn-cancel';
        cancelBtn.textContent = 'Cancelar';
        cancelBtn.addEventListener('click', () => overlay.remove());

        const confirmBtn = document.createElement('button');
        confirmBtn.className = `modal-btn ${confirmClass}`;
        confirmBtn.textContent = confirmText;
        confirmBtn.addEventListener('click', async () => {
            const value = input ? input.value.trim() : '';
            if (input && !value) {
                input.focus();
                input.classList.add('modal-input-error');
                return;
            }
            overlay.remove();
            await onConfirm(value);
        });

        actions.appendChild(cancelBtn);
        actions.appendChild(confirmBtn);
        box.appendChild(actions);
        overlay.appendChild(box);
        document.body.appendChild(overlay);

        // Close on overlay click
        overlay.addEventListener('click', (e) => { if (e.target === overlay) overlay.remove(); });

        // Focus input or confirm button
        setTimeout(() => (input || confirmBtn).focus(), 50);

        // Enter key submits
        if (input) {
            input.addEventListener('keydown', (e) => {
                if (e.key === 'Enter') confirmBtn.click();
                if (e.key === 'Escape') overlay.remove();
            });
        }
    }

    // Run Projects Initialization
    initProjectsSystem();

    // Initial focus
    elements.messageInput.focus();
});
