import { useState, type FormEvent } from "react";
import { coffeeApi, createIdempotencyKey } from "../api/client";
import type { ReviewShift } from "../api/types";
import { useResource } from "../hooks/useResource";
import { formatDateTime } from "../utils/format";
import { Button, ErrorState, Field, Loader, Panel } from "./ui";

function localInput(instant: string) {
  const date = new Date(instant);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}

export function ReviewShiftEditor() {
  const [venueId, setVenueId] = useState("");
  const venues = useResource(coffeeApi.getAdminVenues);
  const staff = useResource(() => coffeeApi.getAdminStaff(undefined, true));
  const shifts = useResource(
    () => (venueId ? coffeeApi.getReviewShifts(venueId) : Promise.resolve([])),
    [venueId],
  );
  const [shiftId, setShiftId] = useState(createIdempotencyKey);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [ids, setIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const reset = () => {
    setShiftId(createIdempotencyKey());
    setStart("");
    setEnd("");
    setIds([]);
  };
  const edit = (shift: ReviewShift) => {
    setShiftId(shift.id);
    setStart(localInput(shift.starts_at));
    setEnd(localInput(shift.ends_at));
    setIds(shift.staff_ids);
  };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || !venueId || !ids.length) return;
    setBusy(true);
    setError(null);
    try {
      await coffeeApi.saveReviewShift({
        id: shiftId,
        venue_id: venueId,
        staff_ids: ids,
        starts_at: new Date(start).toISOString(),
        ends_at: new Date(end).toISOString(),
      });
      reset();
      await shifts.reload();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason
          : new Error("Не удалось сохранить смену"),
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel>
      <h2>Расписание бариста</h2>
      <form className="form" onSubmit={(event) => void save(event)}>
        <Field label="Заведение">
          <select
            value={venueId}
            disabled={busy}
            onChange={(event) => {
              setVenueId(event.target.value);
              reset();
            }}
          >
            <option value="">Выберите заведение</option>
            {venues.data?.items.map((venue) => (
              <option value={venue.id} key={venue.id}>
                {venue.name}
              </option>
            ))}
          </select>
        </Field>
        {(venues.loading || staff.loading || shifts.loading) && <Loader />}
        {venueId && (
          <>
            {shifts.data
              ?.filter((shift) => shift.venue_id === venueId)
              .map((shift) => (
                <Button
                  key={shift.id}
                  type="button"
                  variant="secondary"
                  disabled={busy}
                  onClick={() => edit(shift)}
                >
                  {formatDateTime(shift.starts_at)} —{" "}
                  {formatDateTime(shift.ends_at)}
                </Button>
              ))}
            {!shifts.loading && !shifts.data?.length && <p>Смен пока нет.</p>}
            <Field
              label="Начало смены"
              hint={Intl.DateTimeFormat().resolvedOptions().timeZone}
            >
              <input
                type="datetime-local"
                value={start}
                onChange={(event) => setStart(event.target.value)}
                required
                disabled={busy}
              />
            </Field>
            <Field label="Конец смены">
              <input
                type="datetime-local"
                value={end}
                onChange={(event) => setEnd(event.target.value)}
                required
                disabled={busy}
              />
            </Field>
            {staff.data?.items
              .filter((member) => member.is_active && member.role !== "courier")
              .map((member) => (
                <label key={member.id} className="checkbox">
                  <input
                    type="checkbox"
                    checked={ids.includes(member.id)}
                    disabled={busy}
                    onChange={(event) =>
                      setIds((current) =>
                        event.target.checked
                          ? [...current, member.id]
                          : current.filter((value) => value !== member.id),
                      )
                    }
                  />
                  {member.display_name}
                </label>
              ))}
            <div className="action-row">
              <Button disabled={busy || !ids.length} type="submit">
                Сохранить смену
              </Button>
              <Button
                disabled={busy}
                type="button"
                variant="ghost"
                onClick={reset}
              >
                Новая смена
              </Button>
            </div>
          </>
        )}
        {(error || venues.error || staff.error || shifts.error) && (
          <ErrorState
            error={(error || venues.error || staff.error || shifts.error)!}
            compact
          />
        )}
      </form>
    </Panel>
  );
}
