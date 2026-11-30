/** Whether an attendance day is a day of an approved trip: the Travel status, or a worked day that carries the Travel
 * flag (AT-1). */
export function onTravel(day) {
  return day?.status === 'Travel' || (day?.flags ?? []).some((f) => f.kind === 'Travel');
}
