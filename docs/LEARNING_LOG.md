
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
