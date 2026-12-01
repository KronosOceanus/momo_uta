const SOURCE_LABELS = new Map([['netease', '网易云音乐'], ['qq', 'QQ 音乐']]);

export const sourceLabel = source => SOURCE_LABELS.get(source) ?? source ?? '';

export function sourceFailures(sources){
  const failures = [];
  for(const source of sources ?? []){
    const label = sourceLabel(source?.name);
    if(!label) continue;
    if(source.status==='timeout') failures.push(`${label}超时`);
    else if(source.status==='network_error' || source.status==='bad_response') failures.push(`${label}搜索失败`);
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
