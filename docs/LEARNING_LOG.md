
## Kafka se click analytics

Redirect ke waqt analytics ki database write ka wait karne se user ko delay ho sakta hai. FastAPI ka producer click ko local queue se Kafka ko bhejta hai. Alag consumer service us event ko PostgreSQL mein save karti hai. Consumer ko independently stop aur restart kar sakte hain.

```mermaid
flowchart LR
    U[User] --> A[FastAPI]
    A -->|302| U
    A --> Q[Local queue]
    Q --> P[Producer]
    P --> K[Kafka broker / url-clicks]
    K --> C[Consumer / analytics-group]
    C -->|1. Insert and commit| D[(PostgreSQL click_events)]
    C -->|2. Commit next offset| K
```

- Producer event bhejta hai. Broker topic ke partitions mein events rakhta hai. Consumer unhe padhkar process karta hai.
- Consumer group ek team hai. Kafka har partition ko group ke ek active member ko assign karta hai. Progress har partition ke liye alag save hoti hai.
- Offset partition ke andar message ki position hai. Offset 7 process ho gaya toh consumer 8 commit karta hai. Fresh group earliest available message se shuru hota hai.
- Auto commit off hai. Agar Kafka ki progress pehle save ho gayi aur database write fail hui, toh restart par event chhoot sakta tha.
- main() ek record leta hai. process_message() JSON validate karta hai aur save_click() ko call karta hai. PostgreSQL transaction commit hone ke baad hi consumer Kafka ko next offset batata hai.
- Database commit se pehle crash hua toh pending event phir mil sakta hai. Database commit ke baad aur offset commit se pehle crash hua toh bhi replay ho sakta hai. Same event_id dobara aaye toh primary key aur ON CONFLICT DO NOTHING duplicate row banne se rokte hain. Isi ko idempotency kehte hain.
- Database error par total 3 attempts hote hain. Beech mein 1 aur 2 seconds ka wait hai. Aakhri failure par process exit hota hai. Database theek hone ke baad consumer restart karo.
- Malformed message par us partition ko pause karte hain. Offset pending rehta hai aur baaki partitions chal sakte hain. Restart par wahi bad record dobara mil sakta hai. Iska manual resolution chahiye.
- Ek baar mein ek record aur har record ka alag commit throughput limit karte hain. Kafka retention expire ho sakti hai. Producer ki local queue se Kafka tak pahunchne se pehle bhi event lose ho sakta hai.

## Click Analytics API

`GET /api/v1/links/{short_code}/analytics` sirf development ke liye hai. Auth nahi hai. Default mein 404 milta hai. Local Compose start karne se pehle PowerShell mein `$env:ENABLE_DEV_ANALYTICS = "1"` set karo aur api1, api2 recreate karo. Enable hone par koi bhi reachable client kisi bhi code ki analytics dekh sakta hai. Public deployment mein enable mat karo.

1. FastAPI optional start_date aur end_date parse karta hai. Galat date ya start ke pehle end ho toh 422. Dono dates UTC mein inclusive hain. Ek hi date dene par sirf us side ka filter lagta hai.
2. link_analytics existing get_async_db se AsyncSession leta hai. links mein code check hota hai. Missing code par 404. Existing link ke liye matching events na hon toh total 0 aur dono lists empty.
3. PostgreSQL clicked_at ko UTC date mein convert karke GROUP BY aur COUNT(*) karta hai. ORDER BY se purane din pehle aate hain. Sirf clicks wale din milte hain. Python in daily counts ko jodta hai, raw events load nahi karta.
4. Doosri query mein NULLIF empty string ko NULL banata hai. COALESCE missing domain ko unknown banata hai. Har domain ka count nikal kar highest count pehle aur tie mein domain alphabetically aata hai. LIMIT 10 sirf referrers par hai.
5. Endpoint sirf saved click_events padhta hai. Consumer lag ho toh recent clicks baad mein dikhenge. Default READ COMMITTED mein dono queries ke beech naya commit ho toh results mein thoda difference aa sakta hai.

event_id primary key aur short_code par B-tree index hai. Popular code ki chhoti date range ke liye (short_code, clicked_at) index kam rows scan karne mein help kar sakta hai. Iski storage aur insert cost bhi hai. Abhi index add nahi kiya. Pehle realistic data par EXPLAIN ANALYZE se check karna chahiye.

Tests ke liye migrated local PostgreSQL aur `$env:RUN_ANALYTICS_TESTS = "1"` use karo. `uv run --env-file .env pytest -q tests/test_analytics.py` temporary tables mein data banata hai. Real links aur clicks change nahi hote.

## Click analytics ka composite B-tree index

Local PostgreSQL par migration `a37e51c93bf2` se `idx_click_events_short_code_clicked_at` add kiya. Pehle short_code ki equality se ek link milta hai. Us code ke andar clicked_at sorted hota hai, toh B-tree seedha relevant time range tak pahunch sakta hai. Ye tab useful hai jab bahut saare clicks mein se sirf kuch rows match karein.

`ix_click_events_short_code` ka kaam composite index ka pehla column bhi kar sakta hai. Purana index chhota ho sakta hai aur code-only queries mein useful reh sakta hai. Abhi dono rakhe hain. Extra index disk space leta hai aur har insert par update hota hai. Downgrade sirf naya index hatata hai.

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*) FROM click_events
WHERE short_code = 'LT00001' AND clicked_at >= NOW() - INTERVAL '7 days';
```

| Local measurement | Pehle | Baad mein |
|---|---|---|
| Scan | Bitmap Index Scan (ix_click_events_short_code) + Bitmap Heap Scan | Sequential Scan |
| First execution | 0.863 ms | 0.137 ms |
| Warm median (1 warm-up ke baad 5 runs) | 0.124 ms | 0.089 ms |
| First execution buffers (planning alag) | 2 shared hits, 0 reads | 1 shared hit, 0 reads |

Ek hi short code tha aur 23/23 rows match hui. Poori table ek heap page mein thi. PostgreSQL ne naya index use nahi kiya. Timing ka difference index ka speedup prove nahi karta. Meaningful comparison ke liye alag codes aur 7 din se purane events bhi chahiye.

## 10 lakh synthetic clicks par composite index test

PowerShell se project root mein run karo.

```powershell
Get-Content scripts/benchmark_click_index.sql | docker compose exec -T db psql -X -U shortener -d shortener
```

Temporary table mein 90 din ke 10 lakh events aur 10,000 codes the. LT00001 ke 1 lakh clicks the. Agle 99 codes ko 70% aur baaki codes ko 20% traffic mila. Same transaction mein NOW() fixed tha. Dono plans mein pehla run warm-up tha, phir 5 runs ka median liya.

| Last 7 days COUNT(*) | Single-column index | Composite bhi available |
|---|---|---|
| Scan | Bitmap Heap Scan via short_code index | Index Only Scan |
| Median | 149.560 ms | 10.128 ms |
| Execution buffers per measured run | 12,136 local reads | 34 local hits |
| Matching clicks | 7,792 | 7,792 |

Pehle date filter ne 92,208 rows hatai. Composite scan ne dono conditions index mein lagayi. VACUUM ANALYZE ke baad heap fetches 0 the. Single index 7040 kB tha aur extra composite index 30 MB. Is test mein median lagbhag 14.8x faster tha. Temporary table ke local buffer reads physical disk reads ki guarantee nahi dete. Live inserts aur doosre queries ke results alag ho sakte hain. Public table mein 23 clicks hi rahe.

## Prometheus aur Grafana se monitoring

Redirect slow ho toh pehle dekhna hai ki traffic badha, cache miss hua, SQL slow hua ya Kafka queue badhi. Metrics trend dikhate hain. Root cause confirm karne ke liye logs bhi check karo.

- Prometheus har 10 seconds mein api1:8000 aur api2:8000 ke internal /metrics aur teen exporters se numbers khud maangta hai. Isko pull ya scrape bolte hain. Nginx /metrics block karta hai.
- Grafana Prometheus se PromQL queries ka result lekar graphs banata hai. Dashboard aur datasource files se provision hote hain. Dono services ka data named volumes mein rehta hai.
- Exporter service ki stats ko Prometheus format mein deta hai. Redis memory, PostgreSQL availability aur Kafka analytics-group ka partition lag alag exporters se aate hain. Lag committed offset aur log end ke beech ka gap hai. Exporter up hona aur database up hona alag checks hain.
- Counter badhta hai, jaise requests aur acknowledged clicks. Restart par reset ho sakta hai. Gauge upar neeche hota hai, jaise queue mein pending clicks. Histogram request duration ko cumulative buckets mein count karta hai.
- RPS ke liye `sum(rate(shortener_requests_total[2m]))` har series ki per-second rate nikal kar jodta hai. Error ratio mein 4xx aur 5xx dono hain. Traffic zero ho toh ratio blank ho sakta hai.
- P95 ke liye `histogram_quantile(0.95, sum by (le) (rate(shortener_request_seconds_bucket[2m])))` use hota hai. Pehle workers aur instances ke same upper bound (le) wale buckets combine hote hain. Phir Prometheus bucket ke andar estimate karta hai ki 95% requests kitne time mein complete hui. P99 ke liye 0.99 use karo. Instance percentiles ka average galat ho sakta hai.
- Har API container ke 2 workers apne counters aur histograms us container ke private tmpfs mein likhte hain. Scrape kisi bhi worker ko mile, MultiProcessCollector dono workers ka data combine karta hai. Queue gauge livesum hai. Normal shutdown par worker ka gauge remove hota hai. Abrupt kill par stale gauge container restart tak reh sakta hai. Container restart par tmpfs fresh hota hai.
- Actual URL, short code ya event ID label banega toh har value ki nayi time series banegi. Isse memory aur disk usage badhega. Isliye route template jaise /{short_code} aur status use karte hain.
- Redis hit ratio pehli redirect lookup ka hai. Lock ke baad double-check dobara count nahi hota. Redis error par existing fallback None deta hai, isliye woh bhi miss hai. SQL latency successful API cursor executions ki hai, pool wait aur consumer writes ki nahi.
- Kafka send fail hone par event retry nahi hota, isliye woh failure aur drop dono mein count hota hai. Queue full aur shutdown par bhi drops ho sakte hain. Dono counters jod kar unique losses mat nikalo.
- API CPU aur memory cgroup v2 se aate hain. Memory mein cache included hai. Docker socket, host filesystem aur privileged mode nahi chahiye. Doosre containers ke CPU aur memory ke liye local terminal mein docker stats --no-stream use karo.

Local setup mein ignored .env mein GRAFANA_ADMIN_PASSWORD set karo. GRAFANA_ADMIN_USER ka default admin hai. Password first startup par initialize hota hai. Existing Grafana volume ka password environment change se reset nahi hota. PowerShell mein docker compose build api1 aur phir docker compose up -d chalao. Prometheus targets http://127.0.0.1:9090/targets aur Grafana dashboard http://127.0.0.1:3000/d/url-shortener/url-shortener par check karo.
