/** 把后端的 ISO 时间（UTC）转成“刚刚 / 5 分钟前 / 昨天 / 12月20日”。 */
export function relativeTime(iso) {
  const time = new Date(iso);
  if (Number.isNaN(time.getTime())) return '';
  const minutes = Math.round((Date.now() - time.getTime()) / 60000);
  if (minutes < 1) return '刚刚';
  if (minutes < 60) return `${minutes} 分钟前`;
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (time.getTime() >= today) {
    return `${time.getHours()}:${String(time.getMinutes()).padStart(2, '0')}`;
  }
  if (time.getTime() >= today - 86400000) return '昨天';
  return `${time.getMonth() + 1}月${time.getDate()}日`;
}
