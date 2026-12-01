// Shared year comparison. The catalogue supplies one observation per comparable
// shutdown; the existing glass instrument and motion controller draw the bars.
window.MMGAnnualUsage = (() => {
  const format = new Intl.NumberFormat('en-AU', {maximumFractionDigits: 1});
  const small = new Intl.NumberFormat('en-AU', {maximumFractionDigits: 3});
  const measured = value => Number.isFinite(value) && value >= 0;
  function reading(value) {
    if (value > 0 && value < .001) return '<0.001';
    return (value > 0 && value < .1 ? small : format).format(value);
  }
  function render(host, {title, scope, unit, rows, note, detailsLabel, activeYear}) {
    if (!host) return;
    const ordered = [...(rows || [])].sort((a,b) => a.year-b.year);
    const hasReading = row => measured(row.value) && Number.isInteger(row.count) && row.count > 0;
    const peak = ordered.reduce((max,row) => hasReading(row) ? Math.max(max,row.value) : max, 0);
    const scale = peak > 0 ? 'Full gauge = ' + reading(peak) + ' ' + unit + '.'
      : ordered.some(hasReading) ? 'All measured years recorded 0 ' + unit + '.' : '';
    function scheduleCount(row, kind = '') {
      if (!Number.isInteger(row.expected) || row.expected < 0) return '';
      if (kind && row.expected === row.count) return '';
      if (kind && row.year === activeYear && row.expected === row.count + 1) {
        return '<span class="annual-file-count">1 in progress</span>';
      }
      const count = row.expected + (row.expected === 1 ? ' schedule on file' : ' schedules on file');
      const active = row.year === activeYear ? ' · 1 in progress' : '';
      return '<span class="annual-file-count">' + esc(count + active) + '</span>';
    }
    function basis(row) {
      if (!Number.isInteger(row.measuredCount) || !Number.isInteger(row.estimatedCount)) return '';
      if (row.measuredCount && row.estimatedCount) return 'mixed';
      return row.estimatedCount ? 'planning' : 'recorded';
    }
    function coverage(row, kind) {
      const count = row.count + (row.count === 1 ? ' shutdown' : ' shutdowns');
      if (!kind) return 'Based on ' + count;
      if (kind === 'mixed') return row.measuredCount + ' recorded · ' + row.estimatedCount + ' planning';
      return (kind === 'planning' ? 'Planning average' : 'Recorded average') + ' · ' + count;
    }
    const summary = ordered.map(row => {
      if (!hasReading(row)) {
        const reason = row.reason || 'No comparable shutdown records';
        return '<li class="annual-year annual-missing"><b>'+esc(String(row.year))+'</b><span>'
          + esc(reason)+scheduleCount(row)+'</span></li>';
      }
      const value = reading(row.value);
      const fractionDigits = (value.split('.')[1] || '').length;
      const motion = value.startsWith('<') ? '' : ' data-motion-value="'+row.value+'" data-motion-decimals="'+fractionDigits+'"';
      const kind = basis(row);
      const attribute = kind ? ' data-average-basis="'+kind+'"' : '';
      return '<li class="annual-year"'+attribute+' data-motion-gauge data-year="'+esc(String(row.year))+'"><b>'+esc(String(row.year))+'</b>'
        + markedGauge(row.value,null,peak || 1,'annual-tube')
        + '<span class="annual-value"'+motion+'>'+esc(value)+'</span><small>'+esc(coverage(row,kind))+scheduleCount(row,kind)+'</small></li>';
    }).join('');
    const sources = ordered.flatMap(row => (row.shutdowns || []).map(shut => {
      const hasBasis = Boolean(basis(row));
      let result;
      if (measured(shut.value)) {
        result = esc(reading(shut.value));
        if (hasBasis) result += '<small>'+(shut.estimate ? 'Planning average' : 'Recorded average')+'</small>';
      } else {
        result = hasBasis ? esc(shut.status || '—') : 'Unavailable';
      }
      return '<tr><th scope="row">'+esc(String(row.year))+'</th><td>'+esc(shut.label || '')+
        (shut.detail ? '<small>'+esc(shut.detail)+'</small>' : '')+'</td><td>'+result+'</td></tr>';
    })).join('');
    host.classList.add('annual-usage');
    host.innerHTML = '<div class="annual-heading"><div><h3>'+esc(title)+'</h3><p>'+esc(scope)+'</p></div>'
      + (scale ? '<small>'+esc(scale)+'</small>' : '')+'</div>'
      + (summary ? '<ul class="annual-years">'+summary+'</ul>' : '<p class="annual-empty">No comparable shutdown records for this selection.</p>')
      + (note ? '<p class="annual-note">'+esc(note)+'</p>' : '')
      + (sources ? '<details class="annual-sources"><summary>'+esc(detailsLabel || 'See source shutdowns')+'</summary>'
        + '<table><thead><tr><th>Year</th><th>Shutdown</th><th>'+esc(unit)+'</th></tr></thead><tbody>'+sources+'</tbody></table></details>' : '');
  }
  return {render};
})();
