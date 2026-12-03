(() => {
    const plan = document.getElementById("live-focus-plan");
    if (!plan) return;

    async function refresh() {
        try {
            if (document.hidden || plan.contains(document.activeElement)) return;
            const revision = plan.firstElementChild?.dataset.planRevision || "";
            const response = await fetch("/office/live-plan?" + new URLSearchParams({revision}), {
                cache: "no-store",
            });
            if (response.status === 200 && !plan.contains(document.activeElement)) {
                plan.innerHTML = await response.text();
            }
        } catch {
            // Preserve the current plan if the local server is temporarily unavailable.
        } finally {
            window.setTimeout(refresh, 3000);
        }
    }

    window.setTimeout(refresh, 3000);
})();
