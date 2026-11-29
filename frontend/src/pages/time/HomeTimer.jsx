import { Anchor, Button, Group, Text, Tooltip } from '@mantine/core';
import { IconPlayerPlay, IconPlayerStop, IconRotateClockwise } from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { time as timeApi } from '../../api/time';
import { fmtTime, minutesToHm } from '../../lib/format';
import { toast } from '../../lib/toast';
import { useQuery } from '../../lib/useQuery';
import { ProjectDot } from './parts';
import '../../components/home/home.css';

function elapsed(fromIso, now) {
  const s = Math.max(0, Math.floor((now - Date.parse(fromIso)) / 1000));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return `${h}:${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

/**
 * The project timer at the foot of the Today card on Home; hidden when the company does not track time. It starts,
 * stops and resumes as the timesheet's timer does (TimerCard), on the server's clock; the project, activity and note
 * are picked on the timesheet.
 */
export function HomeTimer() {
  const s = useQuery(() => timeApi.settings(), []);
  if (!s.data?.policy.enabled) return null;
  return <Timer requireProject={!!s.data.policy.requireProject} />;
}

function Timer({ requireProject }) {
  const t = useQuery(() => timeApi.timer(), []);
  const [projectId, setProjectId] = useState(null);
  const [activityId, setActivityId] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(Date.now());
  const running = t.data?.running ?? null;
  // Offset between the server clock and this device so the counter matches what will be recorded.
  const skew = useMemo(() => (t.data ? Date.parse(t.data.serverTime) - Date.now() : 0), [t.data]);
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [running]);
  // A new start keeps the project, activity and note of the entry that last ran here, as the timesheet's timer does.
  useEffect(() => {
    if (running) {
      setProjectId(running.project_id);
      setActivityId(running.activity_id);
      setNote(running.note ?? '');
    }
  }, [running?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (fn, ok) => {
    setBusy(true);
    try {
      await fn();
      toast.ok(ok);
      await t.reload();
    } catch (e) {
      toast.err(e, 'Timer');
    } finally {
      setBusy(false);
    }
  };
  const start = () => act(() => timeApi.start({ projectId, activityId, note: note.trim() || null }), 'Timer started');
  const stop = () => act(() => timeApi.stop(note.trim() || null), 'Time saved');
  const resume = () => act(() => timeApi.resume(), 'Timer resumed');
  const what = running ? [running.project_name ?? 'No project', running.activity_name, running.note].filter(Boolean).join(' · ') : null;

  return (
    <div className="hj-home-timer">
      <div className="hj-home-timer-inner">
        <Group justify="space-between" align="baseline" gap="xs" wrap="wrap">
          <Text size="sm" fw={600}>
            Project timer
          </Text>
          <Anchor component={Link} to="/me/timesheet" size="sm">
            Open timesheet
          </Anchor>
        </Group>
        <div className="hj-home-timer-row">
          <div style={{ minWidth: 0 }}>
            {running?.started_at ? (
              <>
                <div className="hj-home-timer-clock">{elapsed(running.started_at, now + skew)}</div>
                <div className="hj-home-timer-what">
                  <ProjectDot color={running.project_color} />
                  <span>{what}</span>
                </div>
                <Text size="xs" c="dimmed" mt={4}>
                  Tracking since {fmtTime(running.started_at)}
                </Text>
              </>
            ) : (
              <>
                <Text size="sm" c="dimmed">
                  Today: {minutesToHm(t.data?.todayMin ?? 0)} logged
                </Text>
                {requireProject && !projectId ? (
                  <Text size="xs" c="dimmed" mt={2}>
                    Pick a project on your timesheet to start.
                  </Text>
                ) : null}
              </>
            )}
          </div>
          <Group gap="xs" wrap="nowrap">
            {running ? (
              <Button variant="default" leftSection={<IconPlayerStop size={16} stroke={1.8} />} loading={busy} onClick={stop}>
                Stop
              </Button>
            ) : (
              <>
                {t.data?.last ? (
                  <Tooltip label={`Resume ${t.data.last.project_name ?? 'last entry'}`}>
                    <Button variant="default" leftSection={<IconRotateClockwise size={16} stroke={1.6} />} loading={busy} onClick={resume}>
                      Resume
                    </Button>
                  </Tooltip>
                ) : null}
                <Button
                  variant="default"
                  leftSection={<IconPlayerPlay size={16} stroke={1.8} />}
                  loading={busy}
                  onClick={start}
                  disabled={requireProject && !projectId}
                >
                  Start
                </Button>
              </>
            )}
          </Group>
        </div>
      </div>
    </div>
  );
}
