import React, { useState, useEffect, useRef } from 'react';
import styles from './OtpModal.module.css';

const OTP_DURATION = 180; // 3 menit dalam detik

function OtpModal({ isOpen, onClose, onVerify, onResend }) {
    const [otp, setOtp] = useState('');
    const [timer, setTimer] = useState(OTP_DURATION);
    const [expired, setExpired] = useState(false);
    const intervalRef = useRef(null);

    useEffect(() => {
        if (isOpen) {
            setTimer(OTP_DURATION);
            setExpired(false);
        }
    }, [isOpen]);

    useEffect(() => {
        if (!isOpen) return;
        if (timer === 0) {
            setExpired(true);
            clearInterval(intervalRef.current);
            return;
        }
        intervalRef.current = setInterval(() => {
            setTimer((prev) => prev - 1);
        }, 1000);
        return () => clearInterval(intervalRef.current);
    }, [timer, isOpen]);

    const handleResend = () => {
        setTimer(OTP_DURATION);
        setExpired(false);
        if (onResend) onResend();
    };

    const handleVerify = () => {
        if (onVerify) onVerify(otp);
    };

    const formatTime = (sec) => {
        const m = String(Math.floor(sec / 60)).padStart(2, '0');
        const s = String(sec % 60).padStart(2, '0');
        return `${m}:${s}`;
    };

    return isOpen ? (
        <div className={styles.otpModalOverlay}>
            <div className={styles.otpModal}>
                <button className={styles.otpClose} onClick={onClose}>×</button>
                <div className={styles.otpTitle}>Verifikasi OTP</div>
                <div className={styles.otpInstruction}>
                    Masukkan kode OTP yang dikirim ke Whatsapp anda:
                </div>
                <input
                    type="text"
                    className={styles.otpInput}
                    value={otp}
                    onChange={e => setOtp(e.target.value.replace(/\D/g, ''))}
                    placeholder="Kode OTP (angka saja)"
                    disabled={expired}
                />
                <div className={styles.otpTimer}>{formatTime(timer)}</div>
                <div className={styles.otpActions}>
                    {expired ? (
                        <button className={styles.otpResendBtn} onClick={handleResend}>
                            Kirim ulang kode
                        </button>
                    ) : (
                        <button className={styles.otpVerifyBtn} onClick={handleVerify} disabled={!otp}>
                            Verifikasi
                        </button>
                    )}
                    <button className={styles.otpCancelBtn} onClick={onClose}>
                        Batal
                    </button>
                </div>
            </div>
        </div>
    ) : null;
}

export default OtpModal;