"""Offline reference list of Indian states / union territories, their major cities and approximate
city-centre coordinates.

Used to validate parent addresses (city must belong to the selected state), to populate the admin
dashboard dropdowns, and to show an approximate map pin when a parent has no precise coordinates.
Covers major cities only; extend the lists as new pickup areas are added.
"""

INDIA_CITY_COORDINATES: dict[str, dict[str, tuple[float, float]]] = {
    "Andhra Pradesh": {
        "Visakhapatnam": (17.6868, 83.2185), "Vijayawada": (16.5062, 80.6480), "Guntur": (16.3067, 80.4365),
        "Nellore": (14.4426, 79.9865), "Kurnool": (15.8281, 78.0373), "Tirupati": (13.6288, 79.4192),
        "Kakinada": (16.9891, 82.2475), "Rajahmundry": (17.0005, 81.8040), "Kadapa": (14.4673, 78.8242),
        "Anantapur": (14.6819, 77.6006), "Eluru": (16.7107, 81.0952), "Ongole": (15.5057, 80.0499),
        "Srikakulam": (18.2949, 83.8938), "Vizianagaram": (18.1067, 83.3956),
    },
    "Arunachal Pradesh": {
        "Itanagar": (27.0844, 93.6053), "Naharlagun": (27.1036, 93.6950), "Pasighat": (28.0660, 95.3260),
        "Tawang": (27.5860, 91.8590), "Ziro": (27.5440, 93.8300), "Bomdila": (27.2645, 92.4159),
        "Tezu": (27.9120, 96.1280),
    },
    "Assam": {
        "Guwahati": (26.1445, 91.7362), "Silchar": (24.8333, 92.7789), "Dibrugarh": (27.4728, 94.9120),
        "Jorhat": (26.7509, 94.2037), "Nagaon": (26.3480, 92.6840), "Tinsukia": (27.4886, 95.3558),
        "Tezpur": (26.6338, 92.8000), "Bongaigaon": (26.4775, 90.5584),
    },
    "Bihar": {
        "Patna": (25.5941, 85.1376), "Gaya": (24.7914, 85.0002), "Bhagalpur": (25.2425, 86.9842),
        "Muzaffarpur": (26.1209, 85.3647), "Darbhanga": (26.1542, 85.8918), "Purnia": (25.7771, 87.4753),
        "Arrah": (25.5560, 84.6630), "Begusarai": (25.4182, 86.1272), "Katihar": (25.5390, 87.5710),
        "Chapra": (25.7796, 84.7499),
    },
    "Chhattisgarh": {
        "Raipur": (21.2514, 81.6296), "Bhilai": (21.1938, 81.3509), "Bilaspur": (22.0797, 82.1409),
        "Korba": (22.3595, 82.7501), "Durg": (21.1904, 81.2849), "Rajnandgaon": (21.0974, 81.0337),
        "Jagdalpur": (19.0748, 82.0080), "Raigarh": (21.8974, 83.3950),
    },
    "Goa": {
        "Panaji": (15.4909, 73.8278), "Margao": (15.2832, 73.9862), "Vasco da Gama": (15.3860, 73.8440),
        "Mapusa": (15.5937, 73.8142), "Ponda": (15.4027, 74.0078),
    },
    "Gujarat": {
        "Ahmedabad": (23.0225, 72.5714), "Surat": (21.1702, 72.8311), "Vadodara": (22.3072, 73.1812),
        "Rajkot": (22.3039, 70.8022), "Bhavnagar": (21.7645, 72.1519), "Jamnagar": (22.4707, 70.0577),
        "Gandhinagar": (23.2156, 72.6369), "Junagadh": (21.5222, 70.4579), "Anand": (22.5645, 72.9289),
        "Navsari": (20.9467, 72.9520), "Morbi": (22.8173, 70.8370), "Bharuch": (21.7051, 72.9959),
    },
    "Haryana": {
        "Gurugram": (28.4595, 77.0266), "Faridabad": (28.4089, 77.3178), "Panipat": (29.3909, 76.9635),
        "Ambala": (30.3782, 76.7767), "Karnal": (29.6857, 76.9905), "Hisar": (29.1492, 75.7217),
        "Rohtak": (28.8955, 76.6066), "Sonipat": (28.9931, 77.0151), "Yamunanagar": (30.1290, 77.2674),
        "Panchkula": (30.6942, 76.8606),
    },
    "Himachal Pradesh": {
        "Shimla": (31.1048, 77.1734), "Dharamshala": (32.2190, 76.3234), "Mandi": (31.7080, 76.9318),
        "Solan": (30.9045, 77.0967), "Kullu": (31.9579, 77.1095), "Manali": (32.2432, 77.1892),
        "Hamirpur": (31.6862, 76.5213), "Una": (31.4685, 76.2708),
    },
    "Jharkhand": {
        "Ranchi": (23.3441, 85.3096), "Jamshedpur": (22.8046, 86.2029), "Dhanbad": (23.7957, 86.4304),
        "Bokaro Steel City": (23.6693, 86.1511), "Deoghar": (24.4829, 86.6960),
        "Hazaribagh": (23.9925, 85.3637), "Giridih": (24.1854, 86.3003),
    },
    "Karnataka": {
        "Bengaluru": (12.9716, 77.5946), "Mysuru": (12.2958, 76.6394), "Mangaluru": (12.9141, 74.8560),
        "Hubballi": (15.3647, 75.1240), "Dharwad": (15.4589, 75.0078), "Belagavi": (15.8497, 74.4977),
        "Kalaburagi": (17.3297, 76.8343), "Ballari": (15.1394, 76.9214), "Davanagere": (14.4644, 75.9218),
        "Shivamogga": (13.9299, 75.5681), "Tumakuru": (13.3379, 77.1173), "Udupi": (13.3409, 74.7421),
        "Vijayapura": (16.8302, 75.7100), "Hassan": (13.0072, 76.0962),
    },
    "Kerala": {
        "Thiruvananthapuram": (8.5241, 76.9366), "Kochi": (9.9312, 76.2673), "Kozhikode": (11.2588, 75.7804),
        "Thrissur": (10.5276, 76.2144), "Kollam": (8.8932, 76.6141), "Kannur": (11.8745, 75.3704),
        "Alappuzha": (9.4981, 76.3388), "Palakkad": (10.7867, 76.6548), "Kottayam": (9.5916, 76.5222),
        "Malappuram": (11.0510, 76.0711),
    },
    "Madhya Pradesh": {
        "Indore": (22.7196, 75.8577), "Bhopal": (23.2599, 77.4126), "Jabalpur": (23.1815, 79.9864),
        "Gwalior": (26.2183, 78.1828), "Ujjain": (23.1765, 75.7885), "Sagar": (23.8388, 78.7378),
        "Rewa": (24.5362, 81.3037), "Satna": (24.6005, 80.8322), "Ratlam": (23.3315, 75.0367),
        "Dewas": (22.9676, 76.0534),
    },
    "Maharashtra": {
        "Mumbai": (19.0760, 72.8777), "Pune": (18.5204, 73.8567), "Nagpur": (21.1458, 79.0882),
        "Thane": (19.2183, 72.9781), "Nashik": (19.9975, 73.7898), "Aurangabad": (19.8762, 75.3433),
        "Navi Mumbai": (19.0330, 73.0297), "Solapur": (17.6599, 75.9064), "Kolhapur": (16.7050, 74.2433),
        "Amravati": (20.9374, 77.7796), "Nanded": (19.1383, 77.3210), "Sangli": (16.8524, 74.5815),
        "Jalgaon": (21.0077, 75.5626), "Akola": (20.7002, 77.0082),
    },
    "Manipur": {
        "Imphal": (24.8170, 93.9368), "Thoubal": (24.6340, 93.9850), "Bishnupur": (24.6060, 93.7790),
        "Churachandpur": (24.3330, 93.6830), "Ukhrul": (25.0500, 94.3600),
    },
    "Meghalaya": {
        "Shillong": (25.5788, 91.8933), "Tura": (25.5138, 90.2036), "Jowai": (25.4500, 92.2000),
        "Nongstoin": (25.5170, 91.2670),
    },
    "Mizoram": {
        "Aizawl": (23.7271, 92.7176), "Lunglei": (22.8800, 92.7300), "Champhai": (23.4560, 93.3280),
        "Serchhip": (23.3000, 92.8500),
    },
    "Nagaland": {
        "Kohima": (25.6751, 94.1086), "Dimapur": (25.9091, 93.7266), "Mokokchung": (26.3220, 94.5130),
        "Tuensang": (26.2670, 94.8330), "Wokha": (26.1000, 94.2670),
    },
    "Odisha": {
        "Bhubaneswar": (20.2961, 85.8245), "Cuttack": (20.4625, 85.8830), "Rourkela": (22.2604, 84.8536),
        "Berhampur": (19.3150, 84.7941), "Sambalpur": (21.4669, 83.9812), "Puri": (19.8135, 85.8312),
        "Balasore": (21.4942, 86.9317), "Bhadrak": (21.0574, 86.4963), "Baripada": (21.9347, 86.7350),
    },
    "Punjab": {
        "Ludhiana": (30.9010, 75.8573), "Amritsar": (31.6340, 74.8723), "Jalandhar": (31.3260, 75.5762),
        "Patiala": (30.3398, 76.3869), "Bathinda": (30.2110, 74.9455), "Mohali": (30.7046, 76.7179),
        "Hoshiarpur": (31.5143, 75.9115), "Pathankot": (32.2643, 75.6421), "Moga": (30.8165, 75.1717),
    },
    "Rajasthan": {
        "Jaipur": (26.9124, 75.7873), "Jodhpur": (26.2389, 73.0243), "Udaipur": (24.5854, 73.7125),
        "Kota": (25.2138, 75.8648), "Ajmer": (26.4499, 74.6399), "Bikaner": (28.0229, 73.3119),
        "Alwar": (27.5530, 76.6346), "Bhilwara": (25.3407, 74.6313), "Sikar": (27.6094, 75.1399),
        "Bharatpur": (27.2152, 77.4930),
    },
    "Sikkim": {
        "Gangtok": (27.3389, 88.6065), "Namchi": (27.1667, 88.3500), "Gyalshing": (27.2890, 88.2580),
        "Mangan": (27.5090, 88.5290),
    },
    "Tamil Nadu": {
        "Chennai": (13.0827, 80.2707), "Coimbatore": (11.0168, 76.9558), "Madurai": (9.9252, 78.1198),
        "Tiruchirappalli": (10.7905, 78.7047), "Salem": (11.6643, 78.1460), "Tirunelveli": (8.7139, 77.7567),
        "Tiruppur": (11.1085, 77.3411), "Vellore": (12.9165, 79.1325), "Erode": (11.3410, 77.7172),
        "Thoothukudi": (8.7642, 78.1348), "Thanjavur": (10.7870, 79.1378), "Hosur": (12.7409, 77.8253),
        "Kanchipuram": (12.8342, 79.7036),
    },
    "Telangana": {
        "Hyderabad": (17.3850, 78.4867), "Secunderabad": (17.4399, 78.4983), "Warangal": (17.9689, 79.5941),
        "Nizamabad": (18.6725, 78.0941), "Karimnagar": (18.4386, 79.1288), "Khammam": (17.2473, 80.1514),
        "Ramagundam": (18.7550, 79.4740), "Mahbubnagar": (16.7488, 77.9850), "Nalgonda": (17.0575, 79.2671),
        "Siddipet": (18.1018, 78.8520),
    },
    "Tripura": {
        "Agartala": (23.8315, 91.2868), "Udaipur": (23.5330, 91.4830), "Dharmanagar": (24.3670, 92.1670),
        "Kailashahar": (24.3330, 92.0000),
    },
    "Uttar Pradesh": {
        "Lucknow": (26.8467, 80.9462), "Kanpur": (26.4499, 80.3319), "Ghaziabad": (28.6692, 77.4538),
        "Agra": (27.1767, 78.0081), "Varanasi": (25.3176, 82.9739), "Meerut": (28.9845, 77.7064),
        "Prayagraj": (25.4358, 81.8463), "Noida": (28.5355, 77.3910), "Bareilly": (28.3670, 79.4304),
        "Aligarh": (27.8974, 78.0880), "Moradabad": (28.8386, 78.7733), "Gorakhpur": (26.7606, 83.3732),
        "Jhansi": (25.4484, 78.5685), "Ayodhya": (26.7922, 82.1998),
    },
    "Uttarakhand": {
        "Dehradun": (30.3165, 78.0322), "Haridwar": (29.9457, 78.1642), "Roorkee": (29.8543, 77.8880),
        "Haldwani": (29.2183, 79.5130), "Rudrapur": (28.9875, 79.4141), "Rishikesh": (30.0869, 78.2676),
        "Nainital": (29.3919, 79.4542),
    },
    "West Bengal": {
        "Kolkata": (22.5726, 88.3639), "Howrah": (22.5958, 88.2636), "Durgapur": (23.5204, 87.3119),
        "Asansol": (23.6739, 86.9524), "Siliguri": (26.7271, 88.3953), "Bardhaman": (23.2324, 87.8615),
        "Kharagpur": (22.3460, 87.2320), "Haldia": (22.0667, 88.0698), "Darjeeling": (27.0410, 88.2663),
    },
    "Andaman and Nicobar Islands": {"Port Blair": (11.6234, 92.7265)},
    "Chandigarh": {"Chandigarh": (30.7333, 76.7794)},
    "Dadra and Nagar Haveli and Daman and Diu": {
        "Daman": (20.3974, 72.8328), "Diu": (20.7144, 70.9874), "Silvassa": (20.2766, 73.0169),
    },
    "Delhi": {"New Delhi": (28.6139, 77.2090), "Delhi": (28.7041, 77.1025)},
    "Jammu and Kashmir": {
        "Srinagar": (34.0837, 74.7973), "Jammu": (32.7266, 74.8570), "Anantnag": (33.7311, 75.1487),
        "Baramulla": (34.1980, 74.3636), "Udhampur": (32.9160, 75.1416), "Kathua": (32.3693, 75.5254),
    },
    "Ladakh": {"Leh": (34.1526, 77.5771), "Kargil": (34.5539, 76.1349)},
    "Lakshadweep": {"Kavaratti": (10.5593, 72.6358)},
    "Puducherry": {
        "Puducherry": (11.9416, 79.8083), "Karaikal": (10.9254, 79.8380), "Mahe": (11.7000, 75.5333),
        "Yanam": (16.7333, 82.2167),
    },
}

INDIA_STATE_CITIES: dict[str, list[str]] = {state: list(cities) for state, cities in INDIA_CITY_COORDINATES.items()}


def is_valid_state_city(state: str, city: str) -> bool:
    return city in INDIA_CITY_COORDINATES.get(state, {})
