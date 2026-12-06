const SOURCE_LABELS = new Map([['netease', '网易云音乐'], ['qq', 'QQ 音乐']]);

export const sourceLabel = source => SOURCE_LABELS.get(source) ?? source ?? '';

export function sourceStatusText(source){
  switch(source?.status){
    case 'timeout': return '搜索超时';
    case 'rate_limited': return '请求频率受限';
    case 'bad_response': return '返回异常';
    case 'network_error': return '搜索失败';
    case 'partial': return '部分结果不可用，结果可能不完整';
    default: return '';
  }
}

export function sourceFailures(sources){
  const failures = [];
  for(const source of sources ?? []){
    if(source?.status === 'partial') continue;
    const label = sourceLabel(source?.name);
    const text = sourceStatusText(source);
    if(label && text) failures.push(`${label}${text}`);
  }
  return failures;
}

export function groupCandidates(candidates, sources){
  // Map preserves the result's source order, then first appearance for unlisted sources.
  const groups = new Map((sources ?? []).map(({name}) => [name, []]));
  for(const candidate of candidates){
    if(!groups.has(candidate.source)) groups.set(candidate.source, []);
    groups.get(candidate.source).push(candidate);
  }
  return [...groups].filter(([, rows]) => rows.length);
}
