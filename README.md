# 🎓 EduSystem — AI-powered Educational Assessment

## Işletmek

```bash
pip install -r requirements.txt
cp .env.example .env
# .env faylyna OpenRouter API açaryny goş
python app.py
```

## Girişler

| Rol | Ulanyjy ady | Parol |
|-----|-------------|-------|
| SuperAdmin | `admin` | `admin123` |
| Test Mugallym | `mugallym1` | `pass123` |

## URL-ler

- **Giriş:** http://localhost:5000/login
- **SuperAdmin:** http://localhost:5000/superadmin/dashboard
- **Mugallym:** http://localhost:5000/teacher/dashboard
- **Talyp quiz:** http://localhost:5000/quiz/{token}

## Funksiýalar

- ✅ SuperAdmin: Mugallym döret/poz/petikle
- ✅ Mugallym: Tema + Quiz + Sorag dolandyryşy
- ✅ AI bilen sorag döretmek (OpenRouter + DeepSeek)
- ✅ Talyp login etmezden quiz çözýär (link bilen)
- ✅ Netijeler analizi (AI + statistika)
- ✅ Wagt çägi (timer)

## API Açary

Sazlamalar → OpenRouter API açaryny girizmeli
https://openrouter.ai/keys
