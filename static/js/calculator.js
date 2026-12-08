/**
 * Интерактивный калькулятор аннуитетных платежей «МедКредит»
 */
(function () {
    const amountInput = document.getElementById('calc-amount');
    const rateInput = document.getElementById('calc-rate');
    const termInput = document.getElementById('calc-term');
    const monthlyEl = document.getElementById('res-monthly');
    const totalEl = document.getElementById('res-total');
    const overpaymentEl = document.getElementById('res-overpayment');
    const applyLink = document.getElementById('calc-apply-link');
    const errorEl = document.getElementById('calc-error');

    if (!amountInput || !rateInput || !termInput) {
        return;
    }

    function formatSom(num) {
        return new Intl.NumberFormat('ru-RU', {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        }).format(num) + ' сом';
    }

    function recalculate() {
        const amount = parseFloat(amountInput.value);
        const annualRate = parseFloat(rateInput.value);
        const term = parseInt(termInput.value, 10);

        if (
            isNaN(amount) || amount < 1000 ||
            isNaN(annualRate) || annualRate < 0 || annualRate > 100 ||
            isNaN(term) || term < 1 || term > 120
        ) {
            if (errorEl) {
                errorEl.classList.remove('d-none');
            }
            monthlyEl.textContent = '—';
            totalEl.textContent = '—';
            overpaymentEl.textContent = '—';
            return;
        }

        if (errorEl) {
            errorEl.classList.add('d-none');
        }

        const monthlyRate = annualRate / 12 / 100;
        let monthlyPayment = 0;

        if (monthlyRate === 0) {
            monthlyPayment = amount / term;
        } else {
            const factor = Math.pow(1 + monthlyRate, term);
            monthlyPayment = amount * ((monthlyRate * factor) / (factor - 1));
        }

        const totalPayment = monthlyPayment * term;
        const overpayment = Math.max(0, totalPayment - amount);

        monthlyEl.textContent = formatSom(monthlyPayment);
        totalEl.textContent = formatSom(totalPayment);
        overpaymentEl.textContent = formatSom(overpayment);

        if (applyLink && applyLink.dataset.baseUrl) {
            const params = new URLSearchParams();
            if (applyLink.dataset.serviceId) {
                params.set('service', applyLink.dataset.serviceId);
            }
            params.set('amount', Math.round(amount));
            params.set('term', term);
            applyLink.href = applyLink.dataset.baseUrl + '?' + params.toString();
        }
    }

    [amountInput, rateInput, termInput].forEach((input) => {
        input.addEventListener('input', recalculate);
        input.addEventListener('change', recalculate);
    });

    recalculate();
})();
